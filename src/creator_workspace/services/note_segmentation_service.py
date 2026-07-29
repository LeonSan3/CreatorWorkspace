from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Protocol
from pydantic import BaseModel


AI_SEGMENTATION_PROMPT = """请分析以下长笔记并仅输出 JSON。
每个 fragment 必须包含 start_index、end_index、suggested_title、fragment_type、summary。
索引使用 Python Unicode 字符位置，左闭右开；不得改写原文，不得遗漏或虚构。
类型限于 idea/dialogue/observation/project_note/scene/shot/music/editing/personal_note/unknown。
summary 只总结原文，1至3句，约30至100个中文字符。
不要把单字、标点、语气词或残缺短语单独作为 fragment。除独立标题外，每个 fragment 建议至少 20 个有效字符；短小内容必须并入相邻语义片段。

原文：
{content}
"""


@dataclass(frozen=True)
class FragmentCandidate:
    start_offset: int
    end_offset: int
    raw_text: str
    suggested_title: str
    fragment_type: str = "unknown"
    summary: str | None = None


class SegmentationProvider(Protocol):
    def segment(self, content: str) -> str: ...


class DisabledSegmentationProvider:
    def segment(self, content: str) -> str:
        raise RuntimeError("尚未配置 AI 拆分 Provider；可以继续使用规则拆分")


class GeminiSegmentationProvider:
    class FragmentRow(BaseModel):
        start_index: int
        end_index: int
        suggested_title: str = ""
        fragment_type: str = "unknown"
        summary: str | None = None

    class Response(BaseModel):
        fragments: list["GeminiSegmentationProvider.FragmentRow"]

    def __init__(self, client, model_resolver):
        self.client = client
        self.model_resolver = model_resolver

    def segment(self, content: str) -> str:
        try:
            result = self.client.generate_structured(
                self.model_resolver("gemini_segmentation_model"),
                AI_SEGMENTATION_PROMPT.format(content=content),
                self.Response,
                task_type="segmentation",
            )
            return result.model_dump_json()
        except Exception as exc:
            raise RuntimeError(f"Gemini AI 拆分失败：{exc}") from exc


class NoteSegmentationService:
    ALLOWED_TYPES = {
        "idea", "dialogue", "observation", "project_note", "scene", "shot",
        "music", "editing", "personal_note", "unknown",
    }

    def __init__(self, provider: SegmentationProvider | None = None):
        self.provider = provider or DisabledSegmentationProvider()

    @property
    def ai_configured(self) -> bool:
        if isinstance(self.provider, DisabledSegmentationProvider):
            return False
        client = getattr(self.provider, "client", None)
        return client.configured if client is not None else True

    def rule_split(self, content: str) -> list[FragmentCandidate]:
        if not content.strip():
            return []
        spans = self._paragraph_spans(content)
        combined: list[tuple[int, int]] = []
        index = 0
        while index < len(spans):
            start, end = spans[index]
            text = content[start:end].strip()
            if self._looks_like_title(text) and index + 1 < len(spans):
                next_start, next_end = spans[index + 1]
                next_text = content[next_start:next_end].strip()
                if next_text and not self._looks_like_title(next_text):
                    combined.append((start, next_end))
                    index += 2
                    continue
            combined.append((start, end))
            index += 1
        candidates = []
        for start, end in combined:
            raw = content[start:end]
            stripped = raw.strip()
            if not stripped:
                continue
            left_trim = len(raw) - len(raw.lstrip())
            right_trim = len(raw.rstrip())
            actual_start, actual_end = start + left_trim, start + right_trim
            exact = content[actual_start:actual_end]
            candidates.append(
                FragmentCandidate(
                    actual_start,
                    actual_end,
                    exact,
                    self._title(exact),
                    self._type(exact),
                )
            )
        return candidates

    @classmethod
    def _merge_tiny_candidates(cls, content: str, candidates: list[FragmentCandidate]) -> list[FragmentCandidate]:
        """Attach AI-produced single characters and broken phrases to a neighbour."""
        if len(candidates) < 2:
            return candidates
        merged: list[FragmentCandidate] = []
        leading_start: int | None = None
        for candidate in candidates:
            meaningful = re.sub(r"[\s\W_]+", "", candidate.raw_text, flags=re.UNICODE)
            if len(meaningful) <= 1:
                if merged:
                    previous = merged[-1]
                    exact = content[previous.start_offset:candidate.end_offset]
                    merged[-1] = FragmentCandidate(
                        previous.start_offset, candidate.end_offset, exact,
                        previous.suggested_title or cls._title(exact),
                        previous.fragment_type, previous.summary,
                    )
                elif leading_start is None:
                    leading_start = candidate.start_offset
                continue
            if leading_start is not None:
                exact = content[leading_start:candidate.end_offset]
                candidate = FragmentCandidate(
                    leading_start, candidate.end_offset, exact,
                    candidate.suggested_title or cls._title(exact),
                    candidate.fragment_type, candidate.summary,
                )
                leading_start = None
            merged.append(candidate)
        if leading_start is not None:
            exact = content[leading_start:candidates[-1].end_offset]
            merged.append(FragmentCandidate(leading_start, candidates[-1].end_offset, exact, cls._title(exact), "unknown"))
        return merged

    def ai_split(self, content: str) -> list[FragmentCandidate]:
        raw_json = self.provider.segment(content)
        try:
            payload = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ValueError("AI 拆分返回的不是合法 JSON") from exc
        rows = payload.get("fragments") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise ValueError("AI 拆分 JSON 缺少 fragments 数组")
        candidates: list[FragmentCandidate] = []
        previous_end = 0
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError("AI fragment 必须是对象")
            try:
                start, end = int(row["start_index"]), int(row["end_index"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("AI fragment 缺少有效的 start_index/end_index") from exc
            if start < 0 or end <= start or end > len(content) or start < previous_end:
                raise ValueError("AI fragment 偏移越界或相互重叠")
            if content[previous_end:start].strip():
                candidates.extend(self._fallback_gap(content, previous_end, start))
            previous_end = end
            fragment_type = str(row.get("fragment_type", "unknown"))
            if fragment_type not in self.ALLOWED_TYPES:
                fragment_type = "unknown"
            exact = content[start:end]
            candidates.append(
                FragmentCandidate(
                    start,
                    end,
                    exact,
                    str(row.get("suggested_title") or self._title(exact))[:255],
                    fragment_type,
                    str(row["summary"]).strip() if row.get("summary") else None,
                )
            )
        if content[previous_end:].strip():
            candidates.extend(self._fallback_gap(content, previous_end, len(content)))
        return self._merge_tiny_candidates(content, candidates)

    def _fallback_gap(self, content: str, start: int, end: int) -> list[FragmentCandidate]:
        """Recover omitted source text locally without allowing the model to rewrite it."""
        gap = content[start:end]
        recovered = []
        for candidate in self.rule_split(gap):
            recovered.append(
                FragmentCandidate(
                    start + candidate.start_offset,
                    start + candidate.end_offset,
                    candidate.raw_text,
                    candidate.suggested_title,
                    candidate.fragment_type,
                    candidate.summary,
                )
            )
        return recovered

    @staticmethod
    def _paragraph_spans(content: str) -> list[tuple[int, int]]:
        spans: list[tuple[int, int]] = []
        for match in re.finditer(r"(?ms)^\s*\S.*?(?=\n[ \t]*\n|\Z)", content):
            start, end = match.span()
            block = content[start:end]
            bullet_matches = list(
                re.finditer(r"(?m)^(?=[ \t]*(?:[-*+]\s+|\d+[.)、]\s*|\d{1,2}:\d{2}\s+))", block)
            )
            if len(bullet_matches) > 1:
                for idx, bullet in enumerate(bullet_matches):
                    part_start = start + bullet.start()
                    part_end = start + (bullet_matches[idx + 1].start() if idx + 1 < len(bullet_matches) else len(block))
                    spans.append((part_start, part_end))
            else:
                spans.append((start, end))
        return spans

    @staticmethod
    def _looks_like_title(text: str) -> bool:
        value = re.sub(r"^#{1,6}\s*", "", text).strip()
        return "\n" not in value and len(value) <= 35 and not re.search(r"[。！？.!?；;：:]$", value)

    @staticmethod
    def _title(text: str) -> str:
        first = text.strip().splitlines()[0]
        first = re.sub(r"^(?:#{1,6}\s*|[-*+]\s+|\d+[.)、]\s*)", "", first).strip()
        return first[:60] or "未命名片段"

    @staticmethod
    def _type(text: str) -> str:
        lowered = text.lower()
        rules = (
            (("台词", "对白", "说：", "says"), "dialogue"),
            (("镜头", "分镜", "shot"), "shot"),
            (("场景", "scene"), "scene"),
            (("配乐", "音乐", "music"), "music"),
            (("剪辑", "转场", "editing"), "editing"),
            (("观察", "发现", "noticed"), "observation"),
            (("项目", "project"), "project_note"),
            (("生活", "日记", "今天"), "personal_note"),
        )
        for keywords, fragment_type in rules:
            if any(keyword in lowered for keyword in keywords):
                return fragment_type
        return "idea"
