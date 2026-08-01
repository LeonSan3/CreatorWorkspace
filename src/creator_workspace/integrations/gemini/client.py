from __future__ import annotations

import logging
import re
import time
from pathlib import Path

from pydantic import BaseModel

from .exceptions import GeminiClientError, GeminiNotConfiguredError
from .models import ConnectionTestResult, GeminiModelInfo

logger = logging.getLogger("creator_workspace.gemini")


class GeminiClient:
    def __init__(self, secret_store, call_logs=None, sdk_factory=None):
        self.secret_store = secret_store
        self.call_logs = call_logs
        self.sdk_factory = sdk_factory
        self._sdk_client = None
        self._sdk_client_key = None

    @property
    def configured(self) -> bool:
        return bool(self.secret_store.get("gemini_api_key"))

    def list_models(self) -> list[GeminiModelInfo]:
        client = self._client()
        try:
            rows = []
            for model in client.models.list():
                actions = tuple(getattr(model, "supported_actions", None) or ())
                supported = not actions or "generateContent" in actions or "generate_content" in actions
                if supported:
                    name = str(getattr(model, "name", "")).removeprefix("models/")
                    rows.append(GeminiModelInfo(name, getattr(model, "display_name", None) or name, getattr(model, "description", "") or "", True))
            return rows
        except Exception as exc:
            raise self._map_error(exc) from exc

    def test_connection(self, model: str | None = None) -> ConnectionTestResult:
        try:
            models = self.list_models()
            if model and model not in {item.name for item in models}:
                return ConnectionTestResult(False, f"API Key 有效，但模型 {model} 不存在或无权限。", len(models), "model_not_found")
            return ConnectionTestResult(True, f"API Key 有效，可用文本模型 {len(models)} 个。", len(models))
        except GeminiClientError as exc:
            return ConnectionTestResult(False, str(exc), 0, exc.code)

    def generate_text(self, model: str, prompt: str, *, task_type: str, system_instruction: str | None = None) -> str:
        started = time.monotonic()
        output = ""
        try:
            config = {"system_instruction": system_instruction} if system_instruction else None
            response = self._with_retry(
                lambda: self._client().models.generate_content(model=model, contents=prompt, config=config)
            )
            output = (response.text or "").strip()
            if not output:
                raise GeminiClientError("Gemini 返回了空内容", "empty_response")
            self._log(task_type, model, "completed", prompt, output, started)
            return output
        except Exception as exc:
            mapped = exc if isinstance(exc, GeminiClientError) else self._map_error(exc)
            self._log(task_type, model, "failed", prompt, "", started, mapped.code, str(mapped))
            raise mapped from exc

    def transcribe_audio(self, model: str, audio_path: Path, prompt: str) -> str:
        """Upload one audio file to Gemini, transcribe it, then remove the remote temporary file."""
        started = time.monotonic()
        uploaded = None
        try:
            client = self._client()
            uploaded = self._with_retry(lambda: client.files.upload(file=str(audio_path)))
            response = self._with_retry(
                lambda: client.models.generate_content(model=model, contents=[prompt, uploaded])
            )
            output = (response.text or "").strip()
            if not output:
                raise GeminiClientError("Gemini 返回了空转写", "empty_response")
            self._log("audio_transcription", model, "completed", audio_path.name, output, started)
            return output
        except Exception as exc:
            mapped = exc if isinstance(exc, GeminiClientError) else self._map_error(exc)
            self._log("audio_transcription", model, "failed", audio_path.name, "", started, mapped.code, str(mapped))
            raise mapped from exc
        finally:
            if uploaded is not None:
                try:
                    self._client().files.delete(name=uploaded.name)
                except Exception:
                    logger.info("Could not remove temporary Gemini upload", exc_info=True)

    def generate_structured(self, model: str, prompt: str, response_schema: type[BaseModel], *, task_type: str) -> BaseModel:
        started = time.monotonic()
        try:
            response = self._with_retry(
                lambda: self._client().models.generate_content(
                    model=model, contents=prompt,
                    config={"response_mime_type": "application/json", "response_schema": response_schema},
                )
            )
            parsed = response.parsed if getattr(response, "parsed", None) is not None else response_schema.model_validate_json(response.text)
            output_count = len(response.text or "")
            self._log(task_type, model, "completed", prompt, "x" * output_count, started)
            return parsed
        except Exception as exc:
            mapped = exc if isinstance(exc, GeminiClientError) else self._map_error(exc)
            self._log(task_type, model, "failed", prompt, "", started, mapped.code, str(mapped))
            raise mapped from exc

    def _client(self):
        key = self.secret_store.get("gemini_api_key")
        if not key:
            raise GeminiNotConfiguredError()
        if self.sdk_factory:
            if self._sdk_client is None or self._sdk_client_key != key:
                self._sdk_client = self.sdk_factory(key)
                self._sdk_client_key = key
            return self._sdk_client
        try:
            from google import genai
            from google.genai import types
            if self._sdk_client is None or self._sdk_client_key != key:
                old_client = self._sdk_client
                self._sdk_client = genai.Client(
                    api_key=key, http_options=types.HttpOptions(timeout=30_000)
                )
                self._sdk_client_key = key
                if old_client is not None and hasattr(old_client, "close"):
                    old_client.close()
            return self._sdk_client
        except ImportError as exc:
            raise GeminiClientError("尚未安装 Google Gen AI SDK", "sdk_missing") from exc

    @staticmethod
    def _map_error(exc: Exception) -> GeminiClientError:
        name, message = exc.__class__.__name__.lower(), str(exc)
        code = getattr(exc, "code", None)
        if code in (401, 403) or "api key" in message.lower(): return GeminiClientError("API Key 无效或没有权限", "invalid_key")
        if code == 404: return GeminiClientError("选择的 Gemini 模型不存在", "model_not_found")
        if code == 429: return GeminiClientError("Gemini 配额不足或请求过于频繁", "quota")
        if "timeout" in name or "timeout" in message.lower(): return GeminiClientError("连接 Gemini 超时", "timeout")
        if "connect" in name or "network" in message.lower(): return GeminiClientError("网络不可用，无法连接 Gemini", "network")
        if isinstance(exc, RuntimeError):
            detail = GeminiClient._safe_error_detail(message)
            logger.warning("Gemini SDK runtime failure: %s", detail)
            return GeminiClientError(f"Gemini SDK 运行错误：{detail}", "sdk_runtime")
        logger.warning("Gemini request failed: %s", exc.__class__.__name__)
        return GeminiClientError("Gemini 请求失败，请检查网络、模型与额度", "request_failed")

    @staticmethod
    def _safe_error_detail(message: str) -> str:
        detail = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[API_KEY]", message or "")
        detail = re.sub(r"(?i)(api[_ -]?key\s*[=:]\s*)\S+", r"\1[REDACTED]", detail)
        detail = re.sub(r"\s+", " ", detail).strip()
        return detail[:240] or "未知 SDK RuntimeError"

    def _with_retry(self, operation):
        for attempt in range(2):
            try:
                return operation()
            except Exception as exc:
                mapped = self._map_error(exc)
                if attempt == 0 and mapped.code in {"timeout", "network", "quota"}:
                    time.sleep(0.15)
                    continue
                raise mapped from exc

    def _log(self, task, model, status, source, output, started, code=None, message=None):
        if not self.call_logs: return
        self.call_logs.record(
            provider="gemini", task_type=task, model=model, status=status,
            input_character_count=len(source), output_character_count=len(output),
            estimated_input_tokens=(len(source) + 3) // 4,
            estimated_output_tokens=(len(output) + 3) // 4,
            duration_ms=int((time.monotonic() - started) * 1000), error_code=code,
            error_message=(message or "")[:500] or None,
        )
