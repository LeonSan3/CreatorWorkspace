from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from creator_workspace.core.exceptions import SummaryError


SUMMARY_PROMPT = """请依据以下语音转录生成简短中文摘要。
要求：
1. 仅总结原文已有内容；
2. 不虚构，不扩写；
3. 1至3句话；
4. 30至100个中文字符左右；
5. 若内容混乱或识别质量较差，使用保守表述；
6. 只输出摘要正文。

语音转录：
{transcript}
"""


@dataclass(frozen=True)
class SummaryResult:
    text: str
    provider: str
    model: str | None = None


class SummaryProvider(Protocol):
    def summarize(self, transcript: str) -> SummaryResult: ...


class DisabledSummaryProvider:
    def summarize(self, transcript: str) -> SummaryResult:
        raise SummaryError("尚未配置摘要 AI Provider；你仍可以手动填写摘要")


class GeminiSummaryProvider:
    def __init__(self, client, model_resolver):
        self.client = client
        self.model_resolver = model_resolver

    def summarize(self, transcript: str) -> SummaryResult:
        try:
            model = self.model_resolver("gemini_summary_model")
            text = self.client.generate_text(
                model, SUMMARY_PROMPT.format(transcript=transcript), task_type="summary"
            )
        except Exception as exc:
            raise SummaryError(f"Gemini 摘要生成失败：{exc}") from exc
        if not text:
            raise SummaryError("摘要 Provider 返回了空内容")
        return SummaryResult(text=text, provider="gemini", model=model)


class SummaryService:
    def __init__(self, provider: SummaryProvider):
        self.provider = provider

    @property
    def is_configured(self) -> bool:
        if isinstance(self.provider, DisabledSummaryProvider):
            return False
        client = getattr(self.provider, "client", None)
        return client.configured if client is not None else True

    def summarize(self, transcript: str) -> SummaryResult:
        transcript = transcript.strip()
        if not transcript:
            raise SummaryError("没有可供摘要的转录文本")
        try:
            return self.provider.summarize(transcript)
        except SummaryError:
            raise
        except Exception as exc:
            raise SummaryError(f"摘要生成失败：{exc}") from exc
