from datetime import datetime, timedelta, timezone

from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.idea_service import IdeaService
from creator_workspace.services.note_segmentation_service import NoteSegmentationService
from creator_workspace.services.search_service import SearchFilters, SearchService
from creator_workspace.services.source_document_service import SourceDocumentService


def test_unified_search_scopes_chinese_english_and_mixed_content(services):
    inbox, _jobs, _engine = services
    search = SearchService(inbox.session_factory)
    text = inbox.create_text("Berlin 雨夜", "中文街道 cinematic light")
    inbox.save_summary(text.id, "夜间拍摄构想")
    idea, _ = IdeaService(inbox.session_factory).convert_from_inbox(text.id)
    IdeaService(inbox.session_factory).update(
        idea.id, title="霓虹城市", content="Berlin 街头人物", summary="mixed 中英摘要", status="active"
    )
    documents = SourceDocumentService(inbox.session_factory)
    document, _ = documents.create(
        title="iPhone 长笔记", source_type="apple_notes", raw_content="电话亭观察\n\n环境声音设计"
    )
    fragments = FragmentService(inbox.session_factory)
    created = fragments.replace_candidates(document.id, NoteSegmentationService().rule_split(document.raw_content))

    assert {item.entity_type for item in search.search("Berlin").items} >= {"inbox", "idea"}
    assert [item.entity_id for item in search.search("夜间拍摄", {"inbox"}).items] == [text.id]
    assert [item.entity_id for item in search.search("Berlin 街头", {"idea"}).items] == [idea.id]
    assert [item.entity_id for item in search.search("电话亭", {"source_document"}).items] == [document.id]
    assert created[0].id in {item.entity_id for item in search.search("电话亭", {"fragment"}).items}


def test_search_index_tracks_edits_archive_delete_and_rebuild(services):
    inbox, _jobs, _engine = services
    search = SearchService(inbox.session_factory)
    item = inbox.create_text("旧标题", "原始关键词")
    assert search.search("原始关键词", {"inbox"}).total == 1
    inbox.save_edited_transcript(item.id, "更新后的独特词语")
    assert search.search("更新后的独特词语", {"inbox"}).total == 1
    assert search.search("原始关键词", {"inbox"}).total == 0
    inbox.archive(item.id)
    assert search.search("独特词语", {"inbox"}).total == 0
    assert search.search("独特词语", {"inbox"}, SearchFilters(include_archived=True)).total == 1
    assert search.rebuild() >= 1
    assert search.search("独特词语", {"inbox"}, SearchFilters(include_archived=True)).total == 1
    inbox.delete(item.id)
    assert search.search("独特词语", {"inbox"}, SearchFilters(include_archived=True)).total == 0


def test_search_status_type_and_date_filters(services):
    inbox, _jobs, _engine = services
    search = SearchService(inbox.session_factory)
    item = inbox.create_text("过滤测试", "filter token")
    assert search.search("filter", {"inbox"}, SearchFilters(content_types=("text",))).total == 1
    assert search.search("filter", {"inbox"}, SearchFilters(content_types=("audio",))).total == 0
    assert search.search("filter", {"inbox"}, SearchFilters(statuses=("unprocessed",))).total == 1
    future = datetime.now(timezone.utc) + timedelta(days=1)
    assert search.search("filter", {"inbox"}, SearchFilters(date_from=future)).total == 0
