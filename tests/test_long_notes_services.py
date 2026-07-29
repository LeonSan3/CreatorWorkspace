from pathlib import Path
import json
import re

import pytest
from sqlalchemy import select

from creator_workspace.db.models import SegmentationBatch
from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.note_segmentation_service import (
    FragmentCandidate,
    NoteSegmentationService,
)
from creator_workspace.services.source_document_service import SourceDocumentService


class JsonProvider:
    def __init__(self, payload: str):
        self.payload = payload

    def segment(self, _content: str) -> str:
        return self.payload


def test_source_document_preserves_raw_note_and_detects_exact_duplicate(services):
    inbox, _jobs, _engine = services
    documents = SourceDocumentService(inbox.session_factory)
    raw = "标题\r\n\r\n中文标点。\nEnglish idea"
    first, created = documents.create(
        title="iPhone 想法", source_type="apple_notes", raw_content=raw, source_device="iPhone"
    )
    duplicate, created_again = documents.create(
        title="另一个标题", source_type="clipboard", raw_content=raw.replace("\r\n", "\n")
    )
    assert created is True
    assert created_again is False
    assert duplicate.id == first.id
    assert documents.get(first.id).raw_content == raw


def test_import_txt_and_markdown_and_reject_rtf(services, tmp_path: Path):
    inbox, _jobs, _engine = services
    documents = SourceDocumentService(inbox.session_factory)
    text_file = tmp_path / "想法.txt"
    text_file.write_text("中文与 English 混合", encoding="utf-8")
    document, created = documents.import_file(text_file)
    assert created and document.source_type == "text_file"
    assert document.raw_content == "中文与 English 混合"
    rtf = tmp_path / "note.rtf"
    rtf.write_text("{\\rtf1 test}", encoding="utf-8")
    with pytest.raises(ValueError, match="暂不支持 RTF"):
        documents.import_file(rtf)


def test_rule_split_combines_short_title_with_body():
    content = "总是在打电话的人\n\n老一辈人的生活习惯，可以发展成一个喜剧场景。\n\n## 清晨街道\n空镜头和环境声。\n\n- 配乐：轻柔钢琴\n- 剪辑：慢节奏"
    candidates = NoteSegmentationService().rule_split(content)
    assert len(candidates) >= 3
    assert candidates[0].raw_text == content[candidates[0].start_offset:candidates[0].end_offset]
    assert "总是在打电话的人" in candidates[0].raw_text
    assert "老一辈人的生活习惯" in candidates[0].raw_text
    assert any(item.fragment_type == "music" for item in candidates)


def test_ai_split_uses_offsets_to_slice_original_and_allows_optional_fields():
    content = "第一个点子。第二个场景。"
    payload = '{"fragments":[{"start_index":0,"end_index":6},{"start_index":6,"end_index":12,"fragment_type":"scene","summary":"第二段。"}]}'
    result = NoteSegmentationService(JsonProvider(payload)).ai_split(content)
    assert result[0].raw_text == content[0:6]
    assert result[0].suggested_title
    assert result[1].fragment_type == "scene"


def test_ai_split_rejects_invalid_json_and_invalid_offsets():
    with pytest.raises(ValueError, match="合法 JSON"):
        NoteSegmentationService(JsonProvider("not-json")).ai_split("内容")
    bad = '{"fragments":[{"start_index":0,"end_index":99}]}'
    with pytest.raises(ValueError, match="偏移"):
        NoteSegmentationService(JsonProvider(bad)).ai_split("内容")


def test_ai_split_recovers_omitted_source_text_with_local_candidates():
    content = "开头观察。\n\n中间不能丢失。\n\n结尾场景。"
    final_start = content.index("结尾")
    payload = (
        '{"fragments":['
        '{"start_index":0,"end_index":5,"suggested_title":"开头"},'
        f'{{"start_index":{final_start},"end_index":{len(content)},"suggested_title":"结尾"}}'
        ']}'
    )
    result = NoteSegmentationService(JsonProvider(payload)).ai_split(content)
    assert any("中间不能丢失" in item.raw_text for item in result)
    assert all(item.raw_text == content[item.start_offset:item.end_offset] for item in result)
    assert result[0].start_offset == 0
    assert result[-1].end_offset == len(content)


def test_ai_split_merges_single_character_fragments_into_neighbours():
    content = "完整的第一段内容。是完整的第二段内容。的完整的第三段内容。"
    first_end = content.index("是")
    second_start = first_end + 1
    second_end = content.index("的", second_start)
    third_start = second_end + 1
    payload = {"fragments": [
        {"start_index": 0, "end_index": first_end, "suggested_title": "第一段"},
        {"start_index": first_end, "end_index": second_start, "suggested_title": "是"},
        {"start_index": second_start, "end_index": second_end, "suggested_title": "第二段"},
        {"start_index": second_end, "end_index": third_start, "suggested_title": "的"},
        {"start_index": third_start, "end_index": len(content), "suggested_title": "第三段"},
    ]}
    result = NoteSegmentationService(JsonProvider(json.dumps(payload, ensure_ascii=False))).ai_split(content)
    assert len(result) == 3
    assert all(len(re.sub(r"[\s\W_]+", "", item.raw_text)) > 1 for item in result)
    assert "".join(item.raw_text for item in result) == content


def make_fragments(services):
    inbox, _jobs, _engine = services
    documents = SourceDocumentService(inbox.session_factory)
    fragments = FragmentService(inbox.session_factory)
    raw = "第一条观察。\n\n第二个场景和台词。"
    document, _ = documents.create(title="长笔记", source_type="apple_notes", raw_content=raw)
    split = NoteSegmentationService().rule_split(raw)
    created = fragments.replace_candidates(document.id, split)
    return inbox, documents, fragments, document, created


def test_fragment_merge_split_restore_and_discard(services):
    _inbox, _documents, fragments, document, created = make_fragments(services)
    assert len(created) == 2
    merged = fragments.merge(created[0].id, 1)
    assert merged.raw_text == document.raw_content[merged.start_offset:merged.end_offset]
    assert len(fragments.list_fragments(document.id)) == 1
    left, right = fragments.split(merged.id, len("第一条观察。"))
    assert left.raw_text + right.raw_text == merged.raw_text
    fragments.update(left.id, edited_text="修改稿", suggested_title="标题", summary="摘要", fragment_type="idea")
    assert fragments.restore_original(left.id).edited_text is None
    fragments.set_review_status(right.id, "discarded")
    assert right.id not in {item.id for item in fragments.list_fragments(document.id)}


def test_fragment_conversion_is_unique_and_keeps_source_relationship(services):
    inbox, _documents, fragments, document, created = make_fragments(services)
    fragment = created[0]
    item, item_created = fragments.convert_to_inbox(fragment.id)
    duplicate_item, item_created_again = fragments.convert_to_inbox(fragment.id)
    idea, idea_created = fragments.convert_to_idea(fragment.id)
    duplicate_idea, idea_created_again = fragments.convert_to_idea(fragment.id)
    assert item_created and not item_created_again and duplicate_item.id == item.id
    assert idea_created and not idea_created_again and duplicate_idea.id == idea.id
    assert item.source_document_id == document.id
    assert item.source_fragment_id == fragment.id
    assert idea.source_fragment_id == fragment.id
    assert inbox.get(item.id).raw_text == fragment.effective_text

    from creator_workspace.services.idea_service import IdeaService

    ideas = IdeaService(inbox.session_factory)
    from_inbox, created_from_inbox = ideas.convert_from_inbox(item.id)
    assert created_from_inbox is False
    assert from_inbox.id == idea.id


def test_near_duplicate_only_warns_without_deleting(services):
    inbox, _documents, fragments, _document, created = make_fragments(services)
    inbox.create_text("已有", created[0].effective_text + " ")
    hint = fragments.duplicate_hint(created[0].id)
    assert hint and hint[0] == "Inbox" and hint[2] >= 0.82
    assert fragments.get(created[0].id) is not None


def test_repeated_segmentation_uses_a_new_active_batch_and_restarts_numbering(services):
    _inbox, _documents, fragments, document, created = make_fragments(services)
    candidates = NoteSegmentationService().rule_split(document.raw_content)
    batch_ids = [fragments.current_batch(document.id).id]

    for method in ("rule", "ai", "rule"):
        replaced_ids = [item.id for item in created]
        created = fragments.replace_candidates(document.id, candidates, method=method)
        current = fragments.list_fragments(document.id)
        assert len(current) == len(candidates)
        assert [item.sequence_number for item in current] == list(range(1, len(current) + 1))
        assert [item.id for item in current] == [item.id for item in created]
        assert all(fragments.get(fragment_id).review_status == "superseded" for fragment_id in replaced_ids)
        batch_ids.append(fragments.current_batch(document.id).id)

    assert len(set(batch_ids)) == 4
    with fragments.session_factory() as session:
        batches = list(session.scalars(
            select(SegmentationBatch)
            .where(SegmentationBatch.source_document_id == document.id)
            .order_by(SegmentationBatch.id)
        ))
        assert [batch.is_active for batch in batches] == [False, False, False, True]
        assert [batch.status for batch in batches[:-1]] == ["superseded"] * 3


def test_regeneration_preserves_converted_content_but_hides_old_candidates(services):
    inbox, _documents, fragments, document, created = make_fragments(services)
    inbox_item, _ = fragments.convert_to_inbox(created[0].id)
    idea, _ = fragments.convert_to_idea(created[1].id)
    converted_ids = {created[0].id, created[1].id}

    candidates = NoteSegmentationService().rule_split(document.raw_content)
    regenerated = fragments.replace_candidates(document.id, candidates, method="rule")

    assert converted_ids.isdisjoint({item.id for item in fragments.list_fragments(document.id)})
    assert all(fragments.get(fragment_id) is not None for fragment_id in converted_ids)
    assert inbox.get(inbox_item.id).source_fragment_id == created[0].id
    assert idea.source_fragment_id == created[1].id
    assert [item.sequence_number for item in regenerated] == list(range(1, len(regenerated) + 1))
    assert fragments.has_converted_content(document.id)


def test_review_operations_keep_visible_sequence_numbers_contiguous(services):
    _inbox, _documents, fragments, document, created = make_fragments(services)
    merged = fragments.merge(created[0].id, 1)
    assert [item.sequence_number for item in fragments.list_fragments(document.id)] == [1]

    left, right = fragments.split(merged.id, max(1, len(merged.raw_text) // 2))
    assert [item.sequence_number for item in fragments.list_fragments(document.id)] == [1, 2]

    fragments.set_review_status(left.id, "discarded")
    remaining = fragments.list_fragments(document.id)
    assert [item.id for item in remaining] == [right.id]
    assert [item.sequence_number for item in remaining] == [1]


def test_bulk_status_and_conversion_use_consistent_single_batch_results(services):
    inbox, _documents, fragments, document, created = make_fragments(services)
    assert fragments.set_review_status_many([item.id for item in created], "accepted") == len(created)
    assert all(item.review_status == "accepted" for item in fragments.list_fragments(document.id))
    converted = fragments.convert_many_to_inbox([item.id for item in created])
    assert len(converted) == len(created)
    assert {item.source_fragment_id for item in converted} == {item.id for item in created}
    assert fragments.list_fragments(document.id) == []
    assert len(inbox.list_items()) == len(created)
