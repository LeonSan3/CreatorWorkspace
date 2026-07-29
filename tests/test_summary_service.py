import pytest

from creator_workspace.core.exceptions import SummaryError
from creator_workspace.services.summary_service import (
    DisabledSummaryProvider, GeminiSummaryProvider,
    SummaryResult,
    SummaryService,
)


class FakeSummaryProvider:
    def summarize(self, transcript: str) -> SummaryResult:
        return SummaryResult(f"摘要：{transcript}", "fake", "test")


def test_summary_service_uses_provider():
    result = SummaryService(FakeSummaryProvider()).summarize("今天记录了一个拍摄想法")
    assert result.text == "摘要：今天记录了一个拍摄想法"
    assert result.provider == "fake"


def test_summary_service_rejects_empty_text():
    with pytest.raises(SummaryError, match="没有可供摘要"):
        SummaryService(FakeSummaryProvider()).summarize("   ")


def test_disabled_provider_has_clear_fallback_message():
    service = SummaryService(DisabledSummaryProvider())
    assert service.is_configured is False
    with pytest.raises(SummaryError, match="尚未配置"):
        service.summarize("有效转录")


def test_long_note_fragment_uses_text_specific_prompt():
    class Client:
        configured = True

        def generate_text(self, model, prompt, task_type):
            self.prompt = prompt
            self.task_type = task_type
            return "片段摘要"

    client = Client()
    service = SummaryService(GeminiSummaryProvider(client, lambda _key: "test-model"))
    result = service.summarize_note_fragment("这是长笔记拆分出来的文字")
    assert result.text == "片段摘要"
    assert client.task_type == "fragment_summary"
    assert "文字笔记" in client.prompt
    assert "不是语音转录" in client.prompt
