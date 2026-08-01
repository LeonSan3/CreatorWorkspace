from pathlib import Path
from types import SimpleNamespace

import pytest

from creator_workspace.core.exceptions import TranscriptionCancelled, TranscriptionError
from creator_workspace.services.transcription_service import RoutedTranscriptionBackend, TranscriptionService


class FakeBackend:
    def __init__(self, segments=None, *, error: Exception | None = None):
        self.segments = segments if segments is not None else [SimpleNamespace(start=0, end=2, text=" 你好世界 ")]
        self.error = error
        self.load_count = 0

    def load(self):
        self.load_count += 1
        if self.error:
            raise self.error

    def transcribe(self, _audio_path: str, _language: str | None):
        return iter(self.segments), SimpleNamespace(language="zh", language_probability=0.98, duration=2.0)


def audio_file(tmp_path: Path) -> Path:
    path = tmp_path / "中文路径" / "语音.wav"
    path.parent.mkdir()
    path.write_bytes(b"RIFF-test-audio")
    return path


def test_transcription_service_returns_structured_result(tmp_path):
    backend = FakeBackend()
    stages = []
    result = TranscriptionService(backend).transcribe(
        audio_file(tmp_path), progress=lambda value, stage: stages.append((value, stage))
    )
    assert result.text == "你好世界"
    assert result.detected_language == "zh"
    assert result.duration_seconds == 2.0
    assert result.segments[0].start == 0
    assert backend.load_count == 1
    assert stages[-1] == (95, "保存结果")


def test_empty_transcription_is_rejected(tmp_path):
    with pytest.raises(TranscriptionError, match="未检测到"):
        TranscriptionService(FakeBackend([])).transcribe(audio_file(tmp_path))


def test_backend_exception_is_converted(tmp_path):
    with pytest.raises(TranscriptionError, match="转写失败"):
        TranscriptionService(FakeBackend(error=RuntimeError("backend unavailable"))).transcribe(audio_file(tmp_path))


def test_cooperative_cancellation(tmp_path):
    with pytest.raises(TranscriptionCancelled):
        TranscriptionService(FakeBackend()).transcribe(
            audio_file(tmp_path), cancel_check=lambda: True
        )


def test_routed_backend_uses_saved_local_model(monkeypatch):
    created = []
    class LocalBackend(FakeBackend):
        def __init__(self, model, device, compute):
            super().__init__(); created.append((model, device, compute))
    monkeypatch.setattr("creator_workspace.services.transcription_service.FasterWhisperBackend", LocalBackend)
    app_settings = SimpleNamespace(get=lambda key, default=None: {"transcription_provider": "local", "local_transcription_model": "turbo"}.get(key, default))
    settings = SimpleNamespace(whisper_model_size="small", whisper_device="auto", whisper_compute_type="auto", gemini_model="gemini-test")
    backend = RoutedTranscriptionBackend(app_settings, settings, SimpleNamespace(get=lambda _key: None), SimpleNamespace())
    backend.load()
    assert created == [("turbo", "auto", "auto")]
