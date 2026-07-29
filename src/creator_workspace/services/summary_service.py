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

NOTE_FRAGMENT_SUMMARY_PROMPT = """请为以下从长篇文字笔记中拆分出的候选片段生成简短中文摘要。
要求：
1. 这是文字笔记片段，不是语音转录；不要提及录音、转写、说话者或识别质量；
2. 仅总结片段本身已有内容，不引入相邻片段或外部信息；
3. 保留关键观点、事实、意图或创作线索；
4. 不虚构，不扩写；
5. 1至3句话，约30至100个中文字符；
6. 只输出摘要正文。

长笔记候选片段：
{text}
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

    def summarize_note_fragment(self, text: str) -> SummaryResult:
        try:
            model = self.model_resolver("gemini_summary_model")
            result = self.client.generate_text(
                model,
                NOTE_FRAGMENT_SUMMARY_PROMPT.format(text=text),
                task_type="fragment_summary",
            )
        except Exception as exc:
            raise SummaryError(f"Gemini 片段摘要生成失败：{exc}") from exc
        if not result:
            raise SummaryError("摘要 Provider 返回了空内容")
        return SummaryResult(text=result, provider="gemini", model=model)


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

    def summarize_note_fragment(self, text: str) -> SummaryResult:
        text = text.strip()
        if not text:
            raise SummaryError("没有可供摘要的文字片段")
        method = getattr(self.provider, "summarize_note_fragment", None)
        if method is None:
            return self.summarize(text)
        try:
            return method(text)
        except SummaryError:
            raise
        except Exception as exc:
            raise SummaryError(f"片段摘要生成失败：{exc}") from exc
