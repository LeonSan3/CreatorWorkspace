from PySide6.QtCore import Qt, QThreadPool, QTimer, Signal, QEvent
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPushButton,
    QComboBox, QLineEdit, QStackedWidget, QTabBar, QVBoxLayout, QWidget, QTextEdit, QPlainTextEdit,
    QToolButton,
)

from creator_workspace.services.inbox_service import InboxService
from creator_workspace.services.job_service import JobService
from creator_workspace.services.idea_service import IdeaService
from creator_workspace.services.summary_service import SummaryService
from creator_workspace.services.transcription_service import TranscriptionService
from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.note_segmentation_service import NoteSegmentationService
from creator_workspace.services.source_document_service import SourceDocumentService
from creator_workspace.services.search_service import SearchService
from creator_workspace.services.project_service import ProjectService
from creator_workspace.core.config import Settings
from creator_workspace.ui.pages.dashboard_page import DashboardPage
from creator_workspace.ui.pages.inbox_page import InboxPage
from creator_workspace.ui.pages.jobs_page import JobsPage
from creator_workspace.ui.pages.ideas_page import IdeasPage
from creator_workspace.ui.pages.long_notes_page import LongNotesPage
from creator_workspace.ui.pages.projects_page import ProjectsPage
from creator_workspace.ui.pages.settings_page import SettingsPage
from creator_workspace.ui.theme_manager import ThemeManager
from creator_workspace.ui.search_dialog import SearchResultsDialog
from creator_workspace.workers.workflow_runner import WorkflowRunner


class MainWindow(QMainWindow):
    search_completed = Signal(object)

    def toggle_top_bar(self) -> None:
        self._top_bar_collapsed = not self._top_bar_collapsed
        self.top_bar.setVisible(not self._top_bar_collapsed)
        self.top_bar_expand.setVisible(self._top_bar_collapsed)
        self._position_top_bar_expand()

    def __init__(
        self,
        inbox_service: InboxService,
        job_service: JobService,
        idea_service: IdeaService,
        transcription_service: TranscriptionService,
        summary_service: SummaryService,
        document_service: SourceDocumentService,
        fragment_service: FragmentService,
        segmentation_service: NoteSegmentationService,
        theme_manager: ThemeManager,
        settings: Settings,
        search_service: SearchService | None = None,
        app_setting_service=None,
        secret_store=None,
        gemini_client=None,
        project_service: ProjectService | None = None,
        cloud_sync_service=None,
        database_sync_service=None,
    ):
        super().__init__()
        self.setWindowTitle("Creator Workspace")
        self.resize(1280, 800)
        self._top_bar_collapsed = False
        self.search_service = search_service or SearchService(inbox_service.session_factory)
        self.project_service = project_service or ProjectService(inbox_service.session_factory)
        self._page_dependencies = dict(
            inbox_service=inbox_service, job_service=job_service, idea_service=idea_service,
            transcription_service=transcription_service, summary_service=summary_service,
            document_service=document_service, fragment_service=fragment_service,
            segmentation_service=segmentation_service, theme_manager=theme_manager,
            settings=settings, app_setting_service=app_setting_service,
            secret_store=secret_store, gemini_client=gemini_client,
            cloud_sync_service=cloud_sync_service,
            database_sync_service=database_sync_service,
        )
        self.detached_windows = []
        self.runner = WorkflowRunner(
            inbox_service,
            job_service,
            transcription_service,
            summary_service,
            self,
            document_service=document_service,
            fragment_service=fragment_service,
            segmentation_service=segmentation_service,
        )
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        top_bar = QWidget()
        self.top_bar = top_bar
        top_bar.setObjectName("topBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(12, 3, 8, 3)
        brand = QLabel("Creator Workspace")
        brand.setObjectName("brand")
        top_layout.addWidget(brand)
        self.navigation = QTabBar()
        self.navigation.setObjectName("topNavigation")
        self.navigation.setExpanding(False)
        self.navigation.setDrawBase(False)
        for label in ("Dashboard", "Inbox", "Long Notes", "Ideas", "Projects", "Jobs", "Settings"):
            self.navigation.addTab(label)
        top_layout.addWidget(self.navigation, 1)
        self.global_scope = QComboBox()
        for label, value in (("全部","all"),("Inbox","inbox"),("Ideas","idea"),("Projects","project"),("Scenes","scene"),("Shots","shot"),("参考资料","reference"),("原始笔记","source_document"),("候选片段","fragment")):
            self.global_scope.addItem(label, value)
        self.global_search = QLineEdit()
        self.global_search.setPlaceholderText("全局检索…  Ctrl+K")
        self.global_search.setClearButtonEnabled(True)
        self.global_search.setMaximumWidth(330)
        top_layout.addWidget(self.global_scope)
        top_layout.addWidget(self.global_search)
        self.detach_button = QPushButton("新窗口")
        self.detach_button.setObjectName("secondaryButton")
        self.detach_button.setToolTip("在独立窗口打开当前栏目，可拖到其他屏幕")
        top_layout.addWidget(self.detach_button)
        shortcut_help = QPushButton("快捷键")
        shortcut_help.setObjectName("secondaryButton")
        shortcut_help.clicked.connect(self.show_shortcut_help)
        top_layout.addWidget(shortcut_help)
        self.top_bar_toggle = QToolButton()
        self.top_bar_toggle.setText("▲")
        self.top_bar_toggle.setObjectName("secondaryButton")
        self.top_bar_toggle.setToolTip("收起顶部导航")
        self.top_bar_toggle.setFixedSize(30, 28)
        top_layout.addWidget(self.top_bar_toggle)
        self.stack = QStackedWidget()
        self.dashboard = DashboardPage(inbox_service)
        self.inbox = InboxPage(
            inbox_service, job_service, idea_service, summary_service, self.runner, self.search_service
        )
        self.ideas = IdeasPage(idea_service, fragment_service, self.search_service)
        self.long_notes = LongNotesPage(
            document_service, fragment_service, segmentation_service,
            summary_service, self.runner, self.search_service,
        )
        self.jobs = JobsPage(job_service, self.runner)
        self.projects = ProjectsPage(self.project_service, app_setting_service, gemini_client, job_service)
        self.settings_page = SettingsPage(
            theme_manager, settings, app_setting_service, secret_store, gemini_client,
            self.search_service, job_service,
            cloud_sync_service,
            database_sync_service,
        )
        pages = (
            self.dashboard,
            self.inbox,
            self.long_notes,
            self.ideas,
            self.projects,
            self.jobs,
            self.settings_page,
        )
        for page in pages:
            self.stack.addWidget(page)
        layout.addWidget(top_bar)
        layout.addWidget(self.stack, 1)
        self.top_bar_expand = QToolButton(central)
        self.top_bar_expand.setText("▼")
        self.top_bar_expand.setToolTip("展开顶部导航")
        self.top_bar_expand.setFixedSize(30, 28)
        self.top_bar_expand.hide()
        self.top_bar_expand.clicked.connect(self.toggle_top_bar)
        self.setCentralWidget(central)
        self.navigation.currentChanged.connect(self._navigate)
        self.inbox.changed.connect(self.dashboard.refresh)
        self.inbox.idea_open_requested.connect(self._open_idea)
        self.inbox.source_open_requested.connect(self._open_long_note)
        self.ideas.source_open_requested.connect(self._open_inbox)
        self.ideas.long_note_open_requested.connect(self._open_long_note)
        self.jobs.inbox_open_requested.connect(self._open_inbox)
        self.long_notes.inbox_open_requested.connect(self._open_inbox)
        self.long_notes.idea_open_requested.connect(self._open_idea)
        self.inbox.settings_requested.connect(lambda: self.navigation.setCurrentIndex(6))
        self.long_notes.settings_requested.connect(lambda: self.navigation.setCurrentIndex(6))
        self.navigation.setCurrentIndex(0)
        self.detach_button.clicked.connect(self.open_current_in_new_window)
        self.top_bar_toggle.clicked.connect(self.toggle_top_bar)
        self.search_dialog = SearchResultsDialog(self)
        self.search_dialog.result_open_requested.connect(self._open_search_result)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True); self.search_timer.setInterval(300)
        self.search_timer.timeout.connect(self._perform_global_search)
        self.search_completed.connect(self._show_global_results)
        self.global_search.textChanged.connect(lambda text: self.search_timer.start() if text.strip() else None)
        self.global_search.returnPressed.connect(self._perform_global_search)
        self._install_shortcuts()
        QApplication.instance().installEventFilter(self)

    def _position_top_bar_expand(self) -> None:
        if hasattr(self, "top_bar_expand"):
            self.top_bar_expand.move(max(4, self.centralWidget().width() - 36), 4)
            self.top_bar_expand.raise_()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_top_bar_expand()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and isinstance(watched, (QTextEdit, QPlainTextEdit)) and event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            delta = event.angleDelta().y()
            if delta > 0: watched.zoomIn(1)
            elif delta < 0: watched.zoomOut(1)
            return bool(delta)
        return super().eventFilter(watched, event)

    def _navigate(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        if index == 0:
            self.dashboard.refresh()
        elif index == 1:
            self.inbox.refresh()
        elif index == 2:
            self.long_notes.refresh_documents()
        elif index == 3:
            self.ideas.refresh()
        elif index == 4:
            self.projects.refresh()
        elif index == 5:
            self.jobs.refresh()

    def _open_inbox(self, inbox_item_id: int) -> None:
        self.navigation.setCurrentIndex(1)
        self.inbox.show_item(inbox_item_id)

    def _open_idea(self, idea_id: int) -> None:
        self.navigation.setCurrentIndex(3)
        self.ideas.refresh()
        self.ideas.show_idea(idea_id)

    def _open_long_note(self, document_id: int, fragment_id: int) -> None:
        self.navigation.setCurrentIndex(2)
        self.long_notes.open_source(document_id, fragment_id)

    def closeEvent(self, event) -> None:
        application = QApplication.instance()
        if application: application.removeEventFilter(self)
        self.runner.shutdown()
        super().closeEvent(event)

    def _install_shortcuts(self) -> None:
        self._shortcuts: list[QShortcut] = []
        for index in range(self.stack.count()):
            self._add_shortcut(f"Ctrl+{index + 1}", lambda value=index: self.navigation.setCurrentIndex(value))
        self._add_shortcut("Ctrl+N", self._new_current)
        self._add_shortcut("Ctrl+S", self._save_current)
        self._add_shortcut("Ctrl+Return", self._confirm_current)
        self._add_shortcut("F5", lambda: self._navigate(self.navigation.currentIndex()))
        self._add_shortcut("Ctrl+K", self._focus_global_search)
        self._add_shortcut("Ctrl+Shift+F", self._focus_global_search)
        self._add_shortcut("Ctrl+F", self._focus_page_search)
        self._add_shortcut("Ctrl+Shift+W", self.open_current_in_new_window)
        self._add_shortcut("Ctrl+Shift+?", self.show_shortcut_help)

    def _add_shortcut(self, keys: str, callback) -> None:
        shortcut = QShortcut(QKeySequence(keys), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(callback)
        self._shortcuts.append(shortcut)

    def _focus_global_search(self) -> None:
        self.global_search.setFocus(); self.global_search.selectAll()

    def _focus_page_search(self) -> None:
        page = self.stack.currentWidget()
        search = getattr(page, "search_edit", None)
        if search is not None:
            search.setFocus(); search.selectAll()
        else:
            self._focus_global_search()

    def _perform_global_search(self) -> None:
        query = self.global_search.text().strip()
        if not query: return
        scope = self.global_scope.currentData()
        scopes = None if scope == "all" else {scope}
        self.global_search.setProperty("activeQuery", query)
        def work():
            try: self.search_completed.emit((query, self.search_service.search(query, scopes=scopes), None))
            except Exception as exc: self.search_completed.emit((query, None, exc))
        QThreadPool.globalInstance().start(work)

    def _show_global_results(self, payload) -> None:
        query, page, error = payload
        if query != self.global_search.text().strip(): return
        if error:
            QMessageBox.warning(self, "检索失败", str(error)); return
        self.search_dialog.set_results(page.items)
        self.search_dialog.setWindowTitle(f"全局检索 · {len(page.items)} 条结果")
        self.search_dialog.show(); self.search_dialog.raise_()

    def _open_search_result(self, result) -> None:
        if result.entity_type == "inbox": self._open_inbox(result.entity_id)
        elif result.entity_type == "idea": self._open_idea(result.entity_id)
        elif result.entity_type == "source_document": self._open_long_note(result.entity_id, None)
        elif result.entity_type == "fragment":
            fragment = self.long_notes.fragments.get(result.entity_id)
            if fragment: self._open_long_note(fragment.source_document_id, fragment.id)
        elif result.entity_type == "project":
            self.navigation.setCurrentIndex(4); self.projects.show_project(result.entity_id)
        elif result.entity_type == "scene":
            scene=self.project_service.get_scene(result.entity_id)
            if scene:self.navigation.setCurrentIndex(4);self.projects.show_project(scene.project_id,scene_id=scene.id)
        elif result.entity_type == "shot":
            shot=self.project_service.get_shot(result.entity_id)
            if shot:self.navigation.setCurrentIndex(4);self.projects.show_project(shot.project_id,shot_id=shot.id)
        elif result.entity_type == "reference":
            ref=self.project_service.get_reference(result.entity_id)
            if ref:self.navigation.setCurrentIndex(4);self.projects.show_project(ref.project_id);self.projects.tabs.setCurrentIndex(4)

    def _new_current(self) -> None:
        index = self.navigation.currentIndex()
        if index == 1:
            self.inbox.create_text()
        elif index == 2:
            self.long_notes.new_document()
        elif index == 4:
            self.projects.create_project()

    def _save_current(self) -> None:
        index = self.navigation.currentIndex()
        focus = QApplication.focusWidget()
        if index == 1:
            if focus is not None and (
                focus is self.inbox.summary_edit or self.inbox.summary_edit.isAncestorOf(focus)
            ):
                self.inbox.save_summary()
            else:
                self.inbox.save_transcript()
        elif index == 2:
            if self.long_notes.current_fragment_id:
                self.long_notes.save_fragment()
            elif self.long_notes.current_document_id is None:
                self.long_notes.save_document(False)
        elif index == 3:
            self.ideas.save()
        elif index == 4:
            self.projects.save()

    def open_current_in_new_window(self) -> None:
        index = self.navigation.currentIndex()
        page = self._create_detached_page(index)
        window = QMainWindow(self)
        window.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        window.setWindowTitle(f"Creator Workspace · {self.navigation.tabText(index)}")
        window.resize(1100, 760); window.setCentralWidget(page); window.show()
        self.detached_windows.append(window)

    def _create_detached_page(self, index: int):
        d = self._page_dependencies
        if index == 0: return DashboardPage(d["inbox_service"])
        if index == 1:
            page = InboxPage(d["inbox_service"], d["job_service"], d["idea_service"], d["summary_service"], self.runner, self.search_service)
            page.idea_open_requested.connect(self._open_idea); page.source_open_requested.connect(self._open_long_note)
            return page
        if index == 2:
            page = LongNotesPage(d["document_service"], d["fragment_service"], d["segmentation_service"], d["summary_service"], self.runner, self.search_service)
            page.inbox_open_requested.connect(self._open_inbox); page.idea_open_requested.connect(self._open_idea)
            return page
        if index == 3:
            page = IdeasPage(d["idea_service"], d["fragment_service"], self.search_service)
            page.source_open_requested.connect(self._open_inbox); page.long_note_open_requested.connect(self._open_long_note)
            return page
        if index == 4: return ProjectsPage(self.project_service, d["app_setting_service"], d["gemini_client"], d["job_service"])
        if index == 5: return JobsPage(d["job_service"], self.runner)
        return SettingsPage(d["theme_manager"], d["settings"], d["app_setting_service"], d["secret_store"], d["gemini_client"], self.search_service, d["job_service"], d["cloud_sync_service"], d["database_sync_service"])

    def _confirm_current(self) -> None:
        index = self.navigation.currentIndex()
        if index == 2 and self.long_notes.current_fragment_id:
            self.long_notes.set_current_status("accepted")
        else:
            self._save_current()

    def show_shortcut_help(self) -> None:
        QMessageBox.information(
            self,
            "键盘快捷键",
            "Ctrl+1…7：切换顶部页面\n"
            "Ctrl+N：新建当前类型内容\n"
            "Ctrl+S：保存当前编辑\n"
            "Ctrl+Enter：确认/接受当前内容\n"
            "F5：刷新当前页面\n"
            "Ctrl+K：聚焦全局检索，Ctrl+F：聚焦当前页面筛选\n"
            "Ctrl+Shift+W：在独立窗口打开当前栏目\n"
            "Ctrl+滚轮：放大/缩小当前文本框文字\n"
            "Delete：删除或放弃当前列表项\n"
            "Enter：打开或接受当前列表项\n"
            "Space：Inbox 音频播放/暂停\n"
            "Esc：关闭系统对话框",
        )
