import os
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QItemSelectionModel, Qt
from PySide6.QtWidgets import (
    QApplication, QAbstractItemView, QHeaderView, QMessageBox, QSizePolicy, QTabBar,
    QScrollArea,
)

from creator_workspace.services.idea_service import IdeaService
from creator_workspace.services.app_setting_service import AppSettingService
from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.note_segmentation_service import NoteSegmentationService
from creator_workspace.services.source_document_service import SourceDocumentService
from creator_workspace.services.summary_service import SummaryResult, SummaryService
from creator_workspace.services.transcription_service import TranscriptionService
from creator_workspace.core.config import Settings
from creator_workspace.ui.main_window import MainWindow
from creator_workspace.ui.theme_manager import ThemeManager


class SlowFakeBackend:
    def load(self):
        pass

    def transcribe(self, _path, _language):
        def segments():
            for index, word in enumerate(("这是", "异步", "转写"), 1):
                time.sleep(0.03)
                yield SimpleNamespace(start=index - 1, end=index, text=word)

        return segments(), SimpleNamespace(language="zh", language_probability=1.0, duration=3.0)


class FakeSummaryProvider:
    def summarize(self, transcript):
        return SummaryResult("异步转写的简短摘要。", "fake")


def make_window(services, tmp_path: Path):
    inbox, jobs, _engine = services
    source = tmp_path / "gui.wav"
    source.write_bytes(b"RIFF-gui-test")
    item = inbox.import_audio(source)
    app = QApplication.instance() or QApplication([])
    ideas = IdeaService(inbox.session_factory)
    documents = SourceDocumentService(inbox.session_factory)
    fragments = FragmentService(inbox.session_factory)
    segmentation = NoteSegmentationService()
    theme = ThemeManager(app, AppSettingService(inbox.session_factory))
    theme.apply()
    window = MainWindow(
        inbox,
        jobs,
        ideas,
        TranscriptionService(SlowFakeBackend()),
        SummaryService(FakeSummaryProvider()),
        documents,
        fragments,
        segmentation,
        theme,
        Settings.model_construct(data_dir=tmp_path / "data", whisper_model_size="small", summary_provider="none"),
    )
    window.show()
    app.processEvents()
    return app, window, item


def wait_until(app, predicate, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_clicking_transcribe_creates_job_without_blocking_gui(services, tmp_path):
    app, window, item = make_window(services, tmp_path)
    window.navigation.setCurrentIndex(1)
    window.inbox.show_item(item.id)
    window.inbox.transcribe_button.click()
    app.processEvents()
    assert window.runner.job_service.list_jobs()
    window.navigation.setCurrentIndex(5)
    app.processEvents()
    assert window.stack.currentIndex() == 5
    assert wait_until(app, lambda: window.inbox.service.get(item.id).transcription_status == "completed")
    window.navigation.setCurrentIndex(1)
    window.inbox.show_item(item.id)
    assert "这是" in window.inbox.edited_transcript.toPlainText()
    window.close()
    app.processEvents()


def test_converted_idea_opens_in_ideas_page(services, tmp_path):
    app, window, item = make_window(services, tmp_path)
    window.inbox.show_item(item.id)
    window.inbox.convert_to_idea()
    app.processEvents()
    assert window.stack.currentIndex() == 3
    assert window.ideas.current_idea_id is not None
    assert window.ideas.source_label.text() == f"Inbox #{item.id}"
    assert window.inbox.service.get(item.id).status == "converted_to_idea"
    assert window.inbox.status_filter.currentData() == "unprocessed"
    window.inbox.status_filter.setCurrentIndex(window.inbox.status_filter.findData("converted_to_idea"))
    app.processEvents()
    assert any(row.id == item.id for row in window.inbox.model.items)
    assert window.inbox.model._status("converted_to_idea") == "✓ 已转 Idea"
    window.close()
    app.processEvents()


def test_jobs_page_cancel_and_retry_button_states(services, tmp_path):
    app, window, item = make_window(services, tmp_path)
    jobs = window.runner.job_service
    failed = jobs.create("transcription", "inbox_item", item.id)
    jobs.start(failed.id)
    jobs.fail(failed.id, "test failure")
    window.jobs.refresh()
    failed_row = next(index for index, job in enumerate(window.jobs.model.jobs) if job.id == failed.id)
    window.jobs.table.selectRow(failed_row)
    app.processEvents()
    assert window.jobs.retry_button.isEnabled()
    assert not window.jobs.cancel_button.isEnabled()

    queued = jobs.create("transcription", "inbox_item", item.id)
    window.jobs.refresh()
    queued_row = next(index for index, job in enumerate(window.jobs.model.jobs) if job.id == queued.id)
    window.jobs.table.selectRow(queued_row)
    app.processEvents()
    assert window.jobs.cancel_button.isEnabled()
    window.jobs.cancel_button.click()
    app.processEvents()
    assert jobs.get(queued.id).status == "cancelled"
    window.close()
    app.processEvents()


def test_long_note_page_paste_save_split_and_source_jump(services, tmp_path, monkeypatch):
    app, window, _item = make_window(services, tmp_path)
    page = window.long_notes
    window.navigation.setCurrentIndex(2)
    page.new_document()
    page.title_edit.setText("创作零散记录")
    page.raw_edit.setPlainText("电话里的人\n\n观察一个总在打电话的角色。\n\n配乐：轻柔钢琴。")
    page.save_document(False)
    assert page.current_document_id is not None
    assert page.documents.get(page.current_document_id).raw_content.startswith("电话里的人")
    page.rule_split()
    assert page.model.rowCount() >= 2
    first = page.model.fragment_at(0)
    page.show_fragment(first.id)
    assert page.fragment_raw.toPlainText()
    before_merge = page.model.rowCount()
    page.merge_down.click()
    app.processEvents()
    assert page.model.rowCount() == before_merge - 1
    merged = page.fragments.get(page.current_fragment_id)
    cursor = page.fragment_edited.textCursor()
    cursor.setPosition(max(1, len(merged.raw_text) // 2))
    page.fragment_edited.setTextCursor(cursor)
    page.split_button.click()
    app.processEvents()
    assert page.model.rowCount() == before_merge
    all_ids = [fragment.id for fragment in page.model.fragments]
    monkeypatch.setattr(page, "selected_fragment_ids", lambda: all_ids)
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.StandardButton.Ok)
    page.batch_to_idea()
    assert wait_until(app, lambda: len(window.ideas.service.list_ideas()) == len(all_ids))
    ideas = window.ideas.service.list_ideas()
    assert len(ideas) == len(all_ids)
    window._open_idea(ideas[0].id)
    assert window.stack.currentIndex() == 3
    window.ideas.source_button.click()
    app.processEvents()
    assert window.stack.currentIndex() == 2
    assert page.current_document_id is not None
    window.close()
    app.processEvents()


def test_dark_theme_switch_keeps_all_main_pages_styled(services, tmp_path):
    app, window, _item = make_window(services, tmp_path)
    window.settings_page.theme_combo.setCurrentIndex(window.settings_page.theme_combo.findData("dark"))
    app.processEvents()
    assert window.settings_page.theme_manager.mode == "dark"
    assert "#15191d" in app.styleSheet()
    assert window.stack.count() == 7
    for index in range(window.stack.count()):
        window.navigation.setCurrentIndex(index)
        app.processEvents()
        assert window.stack.currentWidget().palette().text().color() != window.stack.currentWidget().palette().window().color()
    window.close()
    app.processEvents()


def test_settings_actions_are_compact_and_page_scrolls(services, tmp_path):
    app, window, _item = make_window(services, tmp_path)
    page = window.settings_page
    assert page.findChild(QScrollArea) is not None
    for button in (
        page.save_key_button,
        page.save_models_button,
        page.database_configure,
        page.database_sync,
        page.database_push,
        page.database_pull,
    ):
        assert button.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Fixed
    window.close()
    app.processEvents()


def test_top_navigation_ideas_layout_and_keyboard_shortcuts(services, tmp_path):
    app, window, _item = make_window(services, tmp_path)
    assert isinstance(window.navigation, QTabBar)
    assert window.navigation.count() == 7
    assert window.ideas.table.horizontalHeader().sectionResizeMode(0) == QHeaderView.ResizeMode.Stretch
    assert window.ideas.table.horizontalHeader().sectionResizeMode(1) == QHeaderView.ResizeMode.Stretch
    assert window.ideas.text_splitter.orientation() == Qt.Orientation.Vertical
    assert {shortcut.key().toString() for shortcut in window._shortcuts} >= {
        "Ctrl+1", "Ctrl+2", "Ctrl+N", "Ctrl+S", "Ctrl+Return", "F5", "Ctrl+K", "Ctrl+F"
    }
    assert {shortcut.key().toString() for shortcut in window.ideas._shortcuts} >= {
        "Del", "Return", "Ctrl+Shift+A"
    }
    stack_height = window.stack.height()
    window.top_bar_toggle.click(); app.processEvents()
    assert window.top_bar.isHidden()
    assert not window.top_bar_expand.isHidden()
    assert window.stack.height() > stack_height
    window.top_bar_expand.click(); app.processEvents()
    assert not window.navigation.isHidden()
    window.close()
    app.processEvents()


def test_global_and_page_search_open_original_records(services, tmp_path):
    app, window, _item = make_window(services, tmp_path)
    item = window.inbox.service.create_text("全局检索目标", "Berlin creator workspace")
    window.global_search.setText("Berlin")
    window.global_scope.setCurrentIndex(window.global_scope.findData("inbox"))
    window._perform_global_search()
    assert wait_until(app, lambda: bool(window.search_dialog.results))
    assert window.search_dialog.results[0].entity_id == item.id
    window.search_dialog.open_current()
    assert window.stack.currentIndex() == 1
    assert window.inbox.current_item_id == item.id

    window.inbox.search_edit.setText("全局检索目标")
    window._focus_page_search()
    assert window.inbox.search_edit.selectedText() == "全局检索目标"
    app.processEvents()
    assert window.inbox.model.rowCount() == 1
    window.close()
    app.processEvents()


def test_inbox_audio_controls_only_show_for_audio_items(services, tmp_path):
    app, window, audio_item = make_window(services, tmp_path)
    window.inbox.show_item(audio_item.id)
    assert not window.inbox.audio_panel.isHidden()
    assert window.inbox.system_player_button.isEnabled()
    assert window.inbox.import_folder_button.isEnabled()
    assert window.inbox.sort_filter.findData("type") >= 0
    text_item = window.inbox.service.create_text("纯文字", "没有音频的记录")
    window.inbox.show_item(text_item.id)
    assert window.inbox.audio_panel.isHidden()
    assert window.inbox.transcript_splitter.orientation() == Qt.Orientation.Vertical
    window.close(); app.processEvents()


def test_long_notes_can_keep_and_switch_multiple_processing_documents(services, tmp_path):
    app, window, _item = make_window(services, tmp_path)
    page = window.long_notes
    first, _ = page.documents.create(title="并行笔记一", source_type="manual", raw_content="一。\n\n二。")
    second, _ = page.documents.create(title="并行笔记二", source_type="manual", raw_content="三。\n\n四。")
    for document in (first, second):
        candidates = page.segmentation.rule_split(document.raw_content)
        page.fragments.replace_candidates(document.id, candidates)
    page.refresh_documents()
    assert "处理中 2" in page.work_queue_label.text()
    first_index = page.document_combo.findData(first.id)
    second_index = page.document_combo.findData(second.id)
    assert first_index >= 0 and second_index >= 0
    page.document_combo.setCurrentIndex(first_index); app.processEvents()
    assert page.current_document_id == first.id
    page.document_combo.setCurrentIndex(second_index); app.processEvents()
    assert page.current_document_id == second.id
    assert page.page_splitter.orientation() == Qt.Orientation.Vertical
    assert page.page_splitter.isCollapsible(0)
    assert page.fragment_text_splitter.orientation() == Qt.Orientation.Horizontal
    assert page.fragment_text_splitter.count() == 2
    assert page.fragment_left_splitter.count() == 2
    assert page.fragment_right_splitter.count() == 2
    window.navigation.setCurrentIndex(2); app.processEvents()
    page.tabs.setCurrentIndex(1); app.processEvents()
    page.toggle_list_button.click(); app.processEvents()
    assert page.table.isHidden()
    assert page.toggle_list_button.text() == "▶"
    page.toggle_list_button.click(); app.processEvents()
    assert not page.table.isHidden()
    page.toggle_review_toolbar_button.click(); app.processEvents()
    assert page.review_toolbar.isHidden()
    page.toggle_review_toolbar_button.click(); app.processEvents()
    assert not page.review_toolbar.isHidden()
    assert page.review_toolbar.height() < page.review_splitter.height() // 2
    assert page.fragment_save.x() > page.fragment_edited.x()
    assert page.fragment_title.width() < page.fragment_detail.width() * 0.55
    assert page.review_status.x() > page.fragment_title.x()
    page.page_splitter.setSizes([0, 900]); app.processEvents()
    assert page.page_splitter.sizes()[0] == 0
    window.close(); app.processEvents()


def test_ai_segmentation_success_refreshes_active_review_list(services, tmp_path):
    class Provider:
        def segment(self, _content):
            return '{"fragments":[{"start_index":0,"end_index":4,"suggested_title":"一"},{"start_index":6,"end_index":10,"suggested_title":"二"}]}'
    app, window, _item = make_window(services, tmp_path)
    page = window.long_notes
    page.segmentation.provider = Provider()
    page.new_document(); page.title_edit.setText("AI 列表刷新")
    page.raw_edit.setPlainText("第一段。\n\n第二段。")
    page.save_document(False); page.ai_split()
    assert wait_until(app, lambda: page.runner.job_service.list_jobs() and page.runner.job_service.list_jobs()[0].status in {"completed", "failed"})
    assert page.runner.job_service.list_jobs()[0].status == "completed"
    assert page.fragments.current_batch(page.current_document_id).method == "ai"
    assert page.model.rowCount() == 2
    window.close(); app.processEvents()


def test_projects_page_and_detached_multi_screen_window(services, tmp_path):
    app, window, _item = make_window(services, tmp_path)
    window.navigation.setCurrentIndex(4)
    window.projects.create_project()
    window.projects.title_edit.setText("多屏项目")
    window.projects.next_edit.setPlainText("在第二块屏幕对照 Long Notes")
    window.projects.save()
    assert window.project_service.list_projects()[0].title == "多屏项目"
    assert window.projects.project_text_splitter.count() == 3
    window.open_current_in_new_window(); app.processEvents()
    assert len(window.detached_windows) == 1
    assert window.detached_windows[0].isVisible()
    assert window.detached_windows[0].windowTitle().endswith("Projects")
    window.detached_windows[0].close(); window.close(); app.processEvents()


def test_ideas_compact_layout_and_multi_selection_delete(services, tmp_path, monkeypatch):
    app, window, _item = make_window(services, tmp_path)
    page = window.ideas
    assert page.title_label.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed
    assert page.layout().stretch(1) == 1
    assert page.table.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection

    for index in range(2):
        item = window.inbox.service.create_text(f"批量点子 {index}", f"正文 {index}")
        page.service.convert_from_inbox(item.id)
    page.refresh()
    selection = page.table.selectionModel()
    flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
    selection.select(page.model.index(0, 0), flags)
    selection.select(page.model.index(1, 0), flags)
    assert len(page.selected_idea_ids()) == 2
    assert page.batch_delete_button.isEnabled()

    questions = []
    def confirm(*args, **kwargs):
        questions.append(args[2])
        return QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", confirm)
    page.delete_selected()
    assert questions == ["确定删除选中的 2 个点子吗？删除后将从当前列表中移除。"]
    assert page.model.rowCount() == 0
    window.close()
    app.processEvents()


def test_long_notes_show_conversion_progress_and_hide_completed_sources(services, tmp_path):
    app, window, _item = make_window(services, tmp_path)
    page = window.long_notes
    document, _ = page.documents.create(title="待清理来源", source_type="manual", raw_content="第一段。\n\n第二段。")
    page.fragments.replace_candidates(document.id, page.segmentation.rule_split(document.raw_content))
    fragment_ids = [item.id for item in page.fragments.list_fragments(document.id)]
    page.fragments.convert_many_to_idea(fragment_ids)
    page.refresh_documents()
    assert page.document_combo.findData(document.id) < 0
    page.document_filter.setCurrentIndex(page.document_filter.findData("completed"))
    app.processEvents()
    index = page.document_combo.findData(document.id)
    assert index >= 0
    assert "Idea 2" in page.document_combo.itemText(index)
    assert "待处理 0" in page.document_combo.itemText(index)
    page.load_document(document.id)
    page.fragment_status_filter.setCurrentIndex(page.fragment_status_filter.findData("converted_idea"))
    app.processEvents()
    assert page.model.rowCount() == 2
    window.close(); app.processEvents()


def test_long_note_action_labels_follow_document_state(services, tmp_path, monkeypatch):
    app, window, _item = make_window(services, tmp_path)
    page = window.long_notes
    window.navigation.setCurrentIndex(2)
    page.new_document()
    assert page.save_button.isVisible()
    assert page.save_split_button.isVisible()
    assert not page.rule_button.isVisible()

    page.title_edit.setText("按钮状态")
    page.raw_edit.setPlainText("第一段。\n\n第二段。")
    page.save_document(False)
    app.processEvents()
    assert not page.save_button.isVisible()
    assert page.rule_button.text() == "生成候选片段"
    assert not page.continue_button.isVisible()

    page.rule_split()
    app.processEvents()
    assert page.rule_button.text() == "重新生成候选片段"
    assert page.ai_button.text() == "AI 重新识别片段"
    assert not page.continue_button.isHidden()
    assert "当前" in page.segmentation_status_label.text()

    old_batch = page.fragments.current_batch(page.current_document_id).id
    confirmation = {}
    def decline_regeneration(*args, **kwargs):
        confirmation["message"] = args[2]
        return QMessageBox.StandardButton.No
    monkeypatch.setattr(QMessageBox, "question", decline_regeneration)
    page.rule_split()
    assert page.fragments.current_batch(page.current_document_id).id == old_batch
    assert f"当前有 {page.model.rowCount()} 个" in confirmation["message"]
    assert "已经移入收件箱或转为正式点子" in confirmation["message"]
    assert "原始笔记不会修改" in confirmation["message"]

    queued = page.runner.job_service.create(
        "note_segmentation", "source_document", page.current_document_id
    )
    assert page.runner.enqueue_note_segmentation(page.current_document_id) == queued.id
    active = [
        job for job in page.runner.job_service.list_jobs()
        if job.job_type == "note_segmentation" and job.target_id == page.current_document_id
        and job.status in {"queued", "running"}
    ]
    assert [job.id for job in active] == [queued.id]
    page._update_action_state()
    assert not page.rule_button.isEnabled()
    assert "正在生成候选片段" in page.segmentation_status_label.text()
    window.close()
    app.processEvents()
