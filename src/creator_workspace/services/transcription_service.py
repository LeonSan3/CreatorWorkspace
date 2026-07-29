from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Protocol

from creator_workspace.core.exceptions import TranscriptionCancelled, TranscriptionError


CancelCheck = Callable[[], bool]
ProgressCallback = Callable[[float, str], None]


@dataclass(frozen=True)
class TranscriptionSegment:
    start: float
    end: float
    text: str


@dataclass(frozen=True)
class TranscriptionResult:
    text: str
    detected_language: str | None
    language_probability: float | None
    duration_seconds: float | None
    segments: list[TranscriptionSegment]


class TranscriptionBackend(Protocol):
    def load(self) -> None: ...

    def transcribe(self, audio_path: str, language: str | None) -> tuple[Iterable[object], object]: ...


class FasterWhisperBackend:
    """Lazily loads one reusable Faster Whisper model."""

    def __init__(self, model_size: str, device: str, compute_type: str):
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type
        self._model = None
        self._load_lock = threading.Lock()

    def load(self) -> None:
        if self._model is not None:
            return
        with self._load_lock:
            if self._model is not None:
                return
            try:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self.model_size, device=self.device, compute_type=self.compute_type
                )
            except Exception as exc:
                raise TranscriptionError(f"Whisper 模型加载失败：{exc}") from exc

    def transcribe(self, audio_path: str, language: str | None) -> tuple[Iterable[object], object]:
        if self._model is None:
            raise TranscriptionError("Whisper 模型尚未加载")
        try:
            return self._model.transcribe(audio_path, language=language, vad_filter=True)
        except Exception as exc:
            raise TranscriptionError(f"音频转写失败：{exc}") from exc


class TranscriptionService:
    def __init__(self, backend: TranscriptionBackend, language: str | None = None):
        self.backend = backend
        self.language = language or None

    def transcribe(
        self,
        audio_path: Path,
        *,
        cancel_check: CancelCheck = lambda: False,
        progress: ProgressCallback = lambda _value, _stage: None,
    ) -> TranscriptionResult:
        audio_path = audio_path.resolve()
        if not audio_path.is_file():
            raise TranscriptionError("音频文件不存在或已被移动")
        if audio_path.stat().st_size == 0:
            raise TranscriptionError("音频文件为空")
        self._check_cancel(cancel_check)
        progress(10, "加载模型")
        try:
            self.backend.load()
            self._check_cancel(cancel_check)
            progress(20, "读取音频")
            segment_iter, info = self.backend.transcribe(str(audio_path), self.language)
            duration = self._number(getattr(info, "duration", None))
            output: list[TranscriptionSegment] = []
            for segment in segment_iter:
                self._check_cancel(cancel_check)
                item = TranscriptionSegment(
                    start=float(getattr(segment, "start", 0.0)),
                    end=float(getattr(segment, "end", 0.0)),
                    text=str(getattr(segment, "text", "")).strip(),
                )
                if item.text:
                    output.append(item)
                if duration and duration > 0:
                    progress(min(90, 20 + (item.end / duration) * 70), "转写中")
                else:
                    progress(min(85, 20 + len(output) * 2), "转写中")
            self._check_cancel(cancel_check)
        except (TranscriptionCancelled, TranscriptionError):
            raise
        except Exception as exc:
            raise TranscriptionError(f"音频转写失败：{exc}") from exc
        text = "\n".join(item.text for item in output).strip()
        if not text:
            raise TranscriptionError("未检测到可转写的语音内容")
        if duration is None and output:
            duration = output[-1].end
        progress(95, "保存结果")
        return TranscriptionResult(
            text=text,
            detected_language=getattr(info, "language", None),
            language_probability=self._number(getattr(info, "language_probability", None)),
            duration_seconds=duration,
            segments=output,
        )

    @staticmethod
    def _check_cancel(cancel_check: CancelCheck) -> None:
        if cancel_check():
            raise TranscriptionCancelled("用户请求取消转写")

    @staticmethod
    def _number(value: object) -> float | None:
        try:
            return float(value) if value is not None else None
        except (TypeError, ValueError):
            return None

