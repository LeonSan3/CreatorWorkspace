from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QDateTime, QItemSelection, Qt, QThreadPool, Signal, QEvent
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QDateTimeEdit, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter, QTabWidget, QTableView,
    QTextEdit, QVBoxLayout, QWidget, QHeaderView, QToolButton, QSizePolicy,
)

from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.services.note_segmentation_service import NoteSegmentationService
from creator_workspace.services.source_document_service import SourceDocumentService
from creator_workspace.services.summary_service import SummaryService
from creator_workspace.ui.models import FragmentTableModel
from creator_workspace.ui.widgets import labeled_text_panel
from creator_workspace.workers.workflow_runner import WorkflowRunner


class LongNotesPage(QWidget):
    inbox_open_requested = Signal(int)
    idea_open_requested = Signal(int)
    settings_requested = Signal()
    batch_finished = Signal(object)

    TYPES = (
        "idea", "dialogue", "observation", "project_note", "scene", "shot",
        "music", "editing", "personal_note", "unknown",
    )

    def __init__(
        self,
        documents: SourceDocumentService,
        fragments: FragmentService,
        segmentation: NoteSegmentationService,
        summary: SummaryService,
        runner: WorkflowRunner,
        search_service=None,
    ):
        super().__init__()
        self.documents = documents
        self.fragments = fragments
        self.segmentation = segmentation
        self.summary = summary
        self.runner = runner
        self.search_service = search_service
        self.current_document_id: int | None = None
        self.current_fragment_id: int | None = None
        self._fragment_list_collapsed = False
        self._review_toolbar_collapsed = False
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 5, 8, 8)
        self.page_splitter = QSplitter(Qt.Orientation.Vertical)
        self.page_splitter.setHandleWidth(7)
        header_panel = QWidget()
        header_root = QVBoxLayout(header_panel)
        header_root.setContentsMargins(0, 0, 0, 0)
        header_root.setSpacing(2)
        header = QHBoxLayout()
        title = QLabel("Long Note Import / 长笔记导入")
        title.setObjectName("pageTitle")
        header.addWidget(title)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索原始笔记")
        self.search_edit.setClearButtonEnabled(True)
        header.addWidget(self.search_edit, 1)
        header.addStretch()
        header.addWidget(QLabel("来源文档"))
        self.work_queue_label = QLabel("处理中 0")
        self.work_queue_label.setProperty("role", "secondary")
        header.addWidget(self.work_queue_label)
        self.document_filter = QComboBox()
        for label, value in (("只看待处理", "active"), ("全部来源", "all"), ("只看已完成", "completed")):
            self.document_filter.addItem(label, value)
        header.addWidget(self.document_filter)
        self.document_combo = QComboBox()
        self.document_combo.setMinimumWidth(260)
        header.addWidget(self.document_combo)
        self.new_button = QPushButton("新建粘贴")
        self.import_button = QPushButton("导入 TXT/MD")
        header.addWidget(self.new_button)
        header.addWidget(self.import_button)
        header_root.addLayout(header)
        description = QLabel("系统会保留完整原文，并把可能独立发展的内容生成候选片段；审核修改不会改变原始笔记。")
        description.setProperty("role", "secondary")
        info = QHBoxLayout()
        info.addWidget(description, 1)
        self.segmentation_status_label = QLabel("尚未选择原始笔记")
        self.segmentation_status_label.setProperty("role", "secondary")
        info.addWidget(self.segmentation_status_label, 1)
        header_root.addLayout(info)
        self.tabs = QTabWidget()
        self.page_splitter.addWidget(header_panel)
        self.page_splitter.addWidget(self.tabs)
        self.page_splitter.setCollapsible(0, True)
        self.page_splitter.setCollapsible(1, False)
        self.page_splitter.setStretchFactor(0, 0)
        self.page_splitter.setStretchFactor(1, 1)
        self.page_splitter.setSizes([72, 900])
        root.addWidget(self.page_splitter, 1)

        source_tab = QWidget()
        source_layout = QVBoxLayout(source_tab)
        metadata = QFormLayout()
        self.title_edit = QLineEdit()
        self.source_type = QComboBox()
        self.source_type.addItem("Apple Notes", "apple_notes")
        self.source_type.addItem("剪贴板", "clipboard")
        self.source_type.addItem("手动", "manual")
        self.device_edit = QLineEdit("iPhone")
        self.created_edit = QDateTimeEdit(QDateTime.currentDateTime())
        self.created_edit.setCalendarPopup(True)
        metadata.addRow("原始标题", self.title_edit)
        metadata.addRow("来源", self.source_type)
        metadata.addRow("来源设备", self.device_edit)
        metadata.addRow("创建时间", self.created_edit)
        source_layout.addLayout(metadata)
        self.raw_edit = QTextEdit()
        self.raw_edit.setPlaceholderText("在这里粘贴 iPhone 备忘录全文。原始换行和内容会完整保存。")
        source_layout.addWidget(self.raw_edit)
        self.stats_label = QLabel("0 字符 · 0 段落")
        self.stats_label.setProperty("role", "secondary")
        source_layout.addWidget(self.stats_label)
        source_buttons = QHBoxLayout()
        self.save_button = QPushButton("保存原文")
        self.save_split_button = QPushButton("保存并生成候选片段")
        self.continue_button = QPushButton("继续审核候选片段")
        self.rule_button = QPushButton("生成候选片段")
        self.ai_button = QPushButton("AI 辅助识别片段")
        for button in (
            self.save_button, self.save_split_button, self.continue_button,
            self.rule_button, self.ai_button,
        ):
            source_buttons.addWidget(button)
        source_layout.addLayout(source_buttons)
        self.tabs.addTab(source_tab, "1. 原文")

        review_tab = QWidget()
        review_layout = QVBoxLayout(review_tab)
        review_layout.setContentsMargins(6, 5, 6, 6)
        review_layout.setSpacing(4)
        self.review_tab = review_tab
        review_tab.installEventFilter(self)
        self.toggle_list_button = QToolButton(review_tab)
        self.toggle_list_button.setText("◀")
        self.toggle_list_button.setToolTip("收起片段列表")
        self.toggle_list_button.setFixedSize(28, 28)
        self.toggle_list_button.setObjectName("overlayCollapseButton")
        self.toggle_review_toolbar_button = QToolButton(review_tab)
        self.toggle_review_toolbar_button.setText("▲")
        self.toggle_review_toolbar_button.setToolTip("收起审核工具栏")
        self.toggle_review_toolbar_button.setFixedSize(28, 28)
        self.toggle_review_toolbar_button.setObjectName("overlayCollapseButton")
        self.review_toolbar = QWidget()
        self.review_toolbar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        review_toolbar_layout = QVBoxLayout(self.review_toolbar)
        review_toolbar_layout.setContentsMargins(0, 0, 0, 0)
        review_toolbar_layout.setSpacing(4)
        fragment_search = QHBoxLayout()
        self.fragment_search_edit = QLineEdit()
        self.fragment_search_edit.setPlaceholderText("仅搜索当前笔记的候选片段")
        self.fragment_search_edit.setClearButtonEnabled(True)
        self.fragment_status_filter = QComboBox()
        for label, value in (
            ("只看待处理", "actionable"), ("全部片段", "all"), ("待审核", "pending"),
            ("已接受，待转化", "accepted"), ("已转 Idea", "converted_idea"),
            ("已转 Inbox", "converted_to_inbox"), ("已放弃", "discarded"),
        ):
            self.fragment_status_filter.addItem(label, value)
        fragment_search.addWidget(self.fragment_search_edit, 1); fragment_search.addWidget(self.fragment_status_filter)
        review_toolbar_layout.addLayout(fragment_search)
        batch = QHBoxLayout()
        self.batch_accept_button = QPushButton("批量接受")
        self.batch_summary_button = QPushButton("批量生成摘要")
        self.batch_inbox_button = QPushButton("批量转为 Inbox")
        self.batch_idea_button = QPushButton("批量转为 Idea")
        self.batch_discard_button = QPushButton("批量放弃")
        for button in (
            self.batch_accept_button, self.batch_summary_button, self.batch_inbox_button,
            self.batch_idea_button, self.batch_discard_button,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            batch.addWidget(button)
        batch.addStretch()
        review_toolbar_layout.addLayout(batch)
        review_layout.addWidget(self.review_toolbar, 0)
        splitter = QSplitter()
        self.review_splitter = splitter
        self.table = QTableView()
        self.model = FragmentTableModel()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        fragment_header = self.table.horizontalHeader()
        fragment_header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        fragment_header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        fragment_header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        fragment_header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        fragment_header.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        fragment_header.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        splitter.addWidget(self.table)
        detail = QWidget()
        self.fragment_detail = detail
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(6, 0, 0, 0)
        detail_layout.setSpacing(4)
        metadata_row = QHBoxLayout()
        metadata_row.setContentsMargins(0, 0, 0, 0)
        metadata_row.setSpacing(18)
        edit_metadata = QFormLayout()
        edit_metadata.setVerticalSpacing(3)
        self.fragment_title = QLineEdit()
        self.fragment_type = QComboBox()
        self.fragment_type.addItems(self.TYPES)
        self.review_status = QLabel("—")
        self.duplicate_label = QLabel("")
        self.duplicate_label.setProperty("role", "warning")
        edit_metadata.addRow("建议标题", self.fragment_title)
        edit_metadata.addRow("建议类型", self.fragment_type)
        status_metadata = QFormLayout()
        status_metadata.setVerticalSpacing(3)
        status_metadata.addRow("审核状态", self.review_status)
        status_metadata.addRow("去重提示", self.duplicate_label)
        metadata_row.addLayout(edit_metadata, 1)
        metadata_row.addLayout(status_metadata, 1)
        detail_layout.addLayout(metadata_row)
        self.fragment_raw = QTextEdit()
        self.fragment_raw.setReadOnly(True)
        self.fragment_context = QTextEdit()
        self.fragment_context.setReadOnly(True)
        self.fragment_edited = QTextEdit()
        self.fragment_summary = QTextEdit()
        self.fragment_save = QPushButton("保存修改")
        self.accept_button = QPushButton("接受")
        self.discard_button = QPushButton("放弃")
        self.restore_button = QPushButton("恢复原文")
        self.merge_up = QPushButton("向上合并")
        self.merge_down = QPushButton("向下合并")
        self.split_button = QPushButton("在光标处拆分")
        edit_actions = QVBoxLayout()
        edit_actions.setSpacing(4)
        for button in (
            self.fragment_save, self.accept_button, self.discard_button, self.restore_button,
            self.merge_up, self.merge_down, self.split_button,
        ):
            button.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            button.setMaximumWidth(112)
            edit_actions.addWidget(button)
        edit_actions.addStretch()
        editable_panel = QWidget()
        editable_layout = QVBoxLayout(editable_panel)
        editable_layout.setContentsMargins(0, 0, 0, 0)
        editable_layout.setSpacing(3)
        editable_layout.addWidget(QLabel("可编辑版本"))
        editable_body = QHBoxLayout()
        editable_body.setContentsMargins(0, 0, 0, 0)
        editable_body.setSpacing(5)
        editable_body.addWidget(self.fragment_edited, 1)
        editable_body.addLayout(edit_actions)
        editable_layout.addLayout(editable_body, 1)
        self.fragment_text_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.fragment_text_splitter.setChildrenCollapsible(False)
        self.fragment_text_splitter.setHandleWidth(7)
        self.fragment_left_splitter = QSplitter(Qt.Orientation.Vertical)
        self.fragment_left_splitter.setChildrenCollapsible(False)
        self.fragment_left_splitter.setHandleWidth(7)
        self.fragment_left_splitter.addWidget(labeled_text_panel("原始片段（只读）", self.fragment_raw))
        self.fragment_left_splitter.addWidget(labeled_text_panel("来源上下文（只读）", self.fragment_context))
        self.fragment_left_splitter.setSizes([320, 220])
        self.fragment_right_splitter = QSplitter(Qt.Orientation.Vertical)
        self.fragment_right_splitter.setChildrenCollapsible(False)
        self.fragment_right_splitter.setHandleWidth(7)
        self.fragment_right_splitter.addWidget(editable_panel)
        self.fragment_right_splitter.addWidget(labeled_text_panel("简短摘要", self.fragment_summary))
        self.fragment_right_splitter.setSizes([410, 130])
        self.fragment_text_splitter.addWidget(self.fragment_left_splitter)
        self.fragment_text_splitter.addWidget(self.fragment_right_splitter)
        self.fragment_text_splitter.setStretchFactor(0, 2)
        self.fragment_text_splitter.setStretchFactor(1, 3)
        self.fragment_text_splitter.setSizes([420, 650])
        detail_layout.addWidget(self.fragment_text_splitter, 1)
        splitter.addWidget(detail)
        splitter.setCollapsible(0, True)
        splitter.setCollapsible(1, False)
        splitter.setSizes([560, 900])
        review_layout.addWidget(splitter, 1)
        self.tabs.addTab(review_tab, "2. 审核与转换")

        self.new_button.clicked.connect(self.new_document)
        self.import_button.clicked.connect(self.import_file)
        self.document_combo.currentIndexChanged.connect(self._document_selected)
        self.raw_edit.textChanged.connect(self._update_stats)
        self.save_button.clicked.connect(lambda: self.save_document(False))
        self.save_split_button.clicked.connect(lambda: self.save_document(True))
        self.continue_button.clicked.connect(lambda: self.tabs.setCurrentIndex(1))
        self.rule_button.clicked.connect(self.rule_split)
        self.ai_button.clicked.connect(self.ai_split)
        self.table.selectionModel().selectionChanged.connect(self._fragment_selected)
        self.fragment_save.clicked.connect(self.save_fragment)
        self.accept_button.clicked.connect(lambda: self.set_current_status("accepted"))
        self.discard_button.clicked.connect(self.discard_selected_with_confirmation)
        self.restore_button.clicked.connect(self.restore_fragment)
        self.merge_up.clicked.connect(lambda: self.merge_fragment(-1))
        self.merge_down.clicked.connect(lambda: self.merge_fragment(1))
        self.split_button.clicked.connect(self.split_fragment)
        self.batch_accept_button.clicked.connect(lambda: self.batch_status("accepted"))
        self.batch_discard_button.clicked.connect(lambda: self.batch_status("discarded"))
        self.batch_summary_button.clicked.connect(self.batch_summary)
        self.batch_inbox_button.clicked.connect(self.batch_to_inbox)
        self.batch_idea_button.clicked.connect(self.batch_to_idea)
        self.toggle_list_button.clicked.connect(self.toggle_fragment_list)
        self.toggle_review_toolbar_button.clicked.connect(self.toggle_review_toolbar)
        self.runner.changed.connect(self._job_changed)
        self.batch_finished.connect(self._batch_finished)
        self.search_edit.textChanged.connect(self.refresh_documents)
        self.fragment_search_edit.textChanged.connect(self.refresh_fragments)
        self.fragment_status_filter.currentIndexChanged.connect(self.refresh_fragments)
        self.document_filter.currentIndexChanged.connect(self.refresh_documents)
        self.refresh_documents()
        self._set_fragment_enabled(False)
        self._install_shortcuts()
        self._update_action_state()
        self._position_review_overlays()

    def toggle_fragment_list(self) -> None:
        self._fragment_list_collapsed = not self._fragment_list_collapsed
        self.table.setVisible(not self._fragment_list_collapsed)
        if not self._fragment_list_collapsed:
            self.review_splitter.setSizes([560, 900])
        self.toggle_list_button.setText("▶" if self._fragment_list_collapsed else "◀")
        self.toggle_list_button.setToolTip(
            "展开片段列表" if self._fragment_list_collapsed else "收起片段列表"
        )

    def toggle_review_toolbar(self) -> None:
        self._review_toolbar_collapsed = not self._review_toolbar_collapsed
        self.review_toolbar.setVisible(not self._review_toolbar_collapsed)
        self.toggle_review_toolbar_button.setText("▼" if self._review_toolbar_collapsed else "▲")
        self.toggle_review_toolbar_button.setToolTip(
            "展开审核工具栏" if self._review_toolbar_collapsed else "收起审核工具栏"
        )
        self._position_review_overlays()

    def _position_review_overlays(self) -> None:
        if not hasattr(self, "review_tab"):
            return
        self.toggle_list_button.move(8, 7)
        self.toggle_review_toolbar_button.move(max(40, self.review_tab.width() - 36), 7)
        self.toggle_list_button.raise_()
        self.toggle_review_toolbar_button.raise_()

    def eventFilter(self, watched, event):
        if watched is getattr(self, "review_tab", None) and event.type() == QEvent.Type.Resize:
            self._position_review_overlays()
        return super().eventFilter(watched, event)

    def _install_shortcuts(self) -> None:
        self._shortcuts = []
        delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table)
        delete.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete.activated.connect(self.discard_selected_with_confirmation)
        enter = QShortcut(QKeySequence(Qt.Key.Key_Return), self.table)
        enter.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        enter.activated.connect(lambda: self.batch_status("accepted"))
        merge_up = QShortcut(QKeySequence("Alt+Up"), self.table)
        merge_up.activated.connect(lambda: self.merge_fragment(-1))
        merge_down = QShortcut(QKeySequence("Alt+Down"), self.table)
        merge_down.activated.connect(lambda: self.merge_fragment(1))
        self._shortcuts.extend((delete, enter, merge_up, merge_down))

    def refresh_documents(self) -> None:
        selected = self.current_document_id
        self.document_combo.blockSignals(True)
        self.document_combo.clear()
        documents = self.documents.list_documents()
        query = self.search_edit.text().strip()
        if query and self.search_service:
            ids = {result.entity_id for result in self.search_service.search(query, {"source_document"}).items}
            documents = [document for document in documents if document.id in ids]
        document_rows = []
        for document in documents:
            all_fragments = self.fragments.list_fragments(document.id, include_hidden=True)
            idea_count = sum(item.review_status in {"converted_to_idea", "converted_to_both"} for item in all_fragments)
            pending_count = sum(item.review_status in {"pending", "accepted", "converted_to_inbox"} for item in all_fragments)
            completed = bool(all_fragments) and pending_count == 0
            document_rows.append((document, idea_count, pending_count, completed))
        view = self.document_filter.currentData()
        if view == "active":
            document_rows = [row for row in document_rows if not row[3]]
        elif view == "completed":
            document_rows = [row for row in document_rows if row[3]]
        processing = 0
        status_labels = {"processing": "处理中", "imported": "待拆分", "reviewed": "已审核", "failed": "失败"}
        for document, idea_count, pending_count, _completed in document_rows:
            if document.status == "processing": processing += 1
            self.document_combo.addItem(
                f"{document.title} · Idea {idea_count} · 待处理 {pending_count} · {status_labels.get(document.status, document.status)}",
                document.id,
            )
        self.work_queue_label.setText(f"当前显示 {len(document_rows)} · 处理中 {processing} · 可随时切换")
        self.document_combo.blockSignals(False)
        if selected:
            index = self.document_combo.findData(selected)
            if index >= 0:
                self.document_combo.setCurrentIndex(index)
            elif self.document_combo.count():
                self.load_document(self.document_combo.itemData(0))
            else:
                self.new_document()
        if self.document_combo.count() and self.current_document_id is None:
            self.load_document(self.document_combo.itemData(0))
        self._update_action_state()

    def new_document(self) -> None:
        self.current_document_id = None
        self.current_fragment_id = None
        self.title_edit.clear()
        self.source_type.setCurrentIndex(0)
        self.device_edit.setText("iPhone")
        self.created_edit.setDateTime(QDateTime.currentDateTime())
        self.raw_edit.setReadOnly(False)
        self.raw_edit.clear()
        self.model.replace([])
        self.tabs.setCurrentIndex(0)
        self._update_action_state()

    def save_document(self, split_after: bool) -> None:
        try:
            document, created = self.documents.create(
                title=self.title_edit.text(),
                source_type=self.source_type.currentData(),
                raw_content=self.raw_edit.toPlainText(),
                source_device=self.device_edit.text(),
                created_at=self.created_edit.dateTime().toPython(),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "无法保存", str(exc))
            return
        self.current_document_id = document.id
        self.refresh_documents()
        self.load_document(document.id)
        if not created:
            QMessageBox.information(self, "重复内容", "此内容已经导入，将打开现有来源文档。")
        if split_after:
            self.rule_split()
        else:
            self._update_action_state()

    def import_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "导入长笔记", "", "文本 (*.txt *.md *.rtf)")
        if not path:
            return
        try:
            document, created = self.documents.import_file(Path(path), source_device="iPhone / Files")
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "导入失败", str(exc))
            return
        self.current_document_id = document.id
        self.refresh_documents()
        self.load_document(document.id)
        if not created:
            QMessageBox.information(self, "重复内容", "此文件内容已经导入。")

    def load_document(self, document_id: int) -> None:
        document = self.documents.get(document_id)
        if not document:
            return
        self.current_document_id = document.id
        self.title_edit.setText(document.title)
        index = self.source_type.findData(document.source_type)
        if index >= 0:
            self.source_type.setCurrentIndex(index)
        self.device_edit.setText(document.source_device or "")
        self.created_edit.setDateTime(QDateTime(document.created_at))
        self.raw_edit.setPlainText(document.raw_content)
        self.raw_edit.setReadOnly(True)
        self.refresh_fragments()
        self._update_action_state()

    def open_source(self, document_id: int, fragment_id: int | None = None) -> None:
        self.load_document(document_id)
        index = self.document_combo.findData(document_id)
        if index >= 0:
            self.document_combo.setCurrentIndex(index)
        if fragment_id:
            self.tabs.setCurrentIndex(1)
            self.show_fragment(fragment_id)

    def rule_split(self) -> None:
        document = self.documents.get(self.current_document_id) if self.current_document_id else None
        if not document:
            QMessageBox.information(self, "生成候选片段", "请先保存原始笔记。")
            return
        if self.fragments.current_batch(document.id) and not self._confirm_regeneration("规则"):
            return
        candidates = self.segmentation.rule_split(document.raw_content)
        self.fragments.replace_candidates(document.id, candidates, method="rule")
        self.refresh_fragments()
        self.tabs.setCurrentIndex(1)

    def ai_split(self) -> None:
        if not self.current_document_id:
            QMessageBox.information(self, "AI 辅助识别片段", "请先保存原始笔记。")
            return
        if not self.segmentation.ai_configured:
            if QMessageBox.question(
                self, "尚未配置 Gemini API",
                "请前往 Settings → AI / Gemini 填写 API Key 并选择模型。\n\n现在打开 AI 设置吗？"
            ) == QMessageBox.StandardButton.Yes:
                self.settings_requested.emit()
            return
        if self.fragments.current_batch(self.current_document_id) and not self._confirm_regeneration("AI"):
            return
        self.runner.enqueue_note_segmentation(self.current_document_id)
        self._update_action_state()

    def refresh_fragments(self) -> None:
        if not self.current_document_id:
            self.model.replace([])
            return
        status = self.fragment_status_filter.currentData()
        fragments = self.fragments.list_fragments(
            self.current_document_id, include_hidden=status != "actionable"
        )
        query = self.fragment_search_edit.text().strip()
        if query and self.search_service:
            ids = {result.entity_id for result in self.search_service.search(query, {"fragment"}).items}
            fragments = [fragment for fragment in fragments if fragment.id in ids]
        if status not in {"actionable", "all"}:
            if status == "converted_idea":
                fragments = [fragment for fragment in fragments if fragment.review_status in {"converted_to_idea", "converted_to_both"}]
            else:
                fragments = [fragment for fragment in fragments if fragment.review_status == status]
        self.model.replace(fragments)
        self.table.resizeColumnsToContents()
        visible_ids = {fragment.id for fragment in fragments}
        if self.current_fragment_id in visible_ids:
            self.show_fragment(self.current_fragment_id)
        elif self.current_fragment_id is not None:
            self._clear_fragment()
        self._update_action_state()

    def show_fragment(self, fragment_id: int) -> None:
        fragment = self.fragments.get(fragment_id)
        if not fragment or fragment.review_status in {"merged", "discarded"}:
            self._clear_fragment()
            return
        self.current_fragment_id = fragment.id
        self.fragment_title.setText(fragment.suggested_title or "")
        self.fragment_type.setCurrentText(fragment.fragment_type)
        self.review_status.setText(self.model._status(fragment.review_status))
        self.fragment_raw.setPlainText(fragment.raw_text)
        document = self.documents.get(fragment.source_document_id)
        if document:
            context_start = max(0, fragment.start_offset - 100)
            context_end = min(len(document.raw_content), fragment.end_offset + 100)
            self.fragment_context.setPlainText(document.raw_content[context_start:context_end])
        self.fragment_edited.setPlainText(fragment.effective_text)
        self.fragment_summary.setPlainText(fragment.summary or "")
        duplicate = self.fragments.duplicate_hint(fragment.id)
        self.duplicate_label.setText(
            f"可能与 {duplicate[0]} #{duplicate[1]} 重复（{duplicate[2]:.0%}）" if duplicate else "未发现明显近似重复"
        )
        self._set_fragment_enabled(True)

    def save_fragment(self) -> None:
        if self.current_fragment_id:
            self.fragments.update(
                self.current_fragment_id,
                edited_text=self.fragment_edited.toPlainText(),
                suggested_title=self.fragment_title.text(),
                summary=self.fragment_summary.toPlainText(),
                fragment_type=self.fragment_type.currentText(),
            )
            self.refresh_fragments()

    def set_current_status(self, status: str) -> None:
        if self.current_fragment_id:
            self.fragments.set_review_status(self.current_fragment_id, status)
            self.refresh_fragments()

    def restore_fragment(self) -> None:
        if self.current_fragment_id:
            self.fragments.restore_original(self.current_fragment_id)
            self.show_fragment(self.current_fragment_id)

    def merge_fragment(self, direction: int) -> None:
        if not self.current_fragment_id:
            return
        try:
            self.fragments.merge(self.current_fragment_id, direction)
        except ValueError as exc:
            QMessageBox.information(self, "无法合并", str(exc))
        self.refresh_fragments()

    def split_fragment(self) -> None:
        if not self.current_fragment_id:
            return
        cursor = self.fragment_edited.textCursor().position()
        try:
            self.save_fragment()
            self.fragments.split(self.current_fragment_id, cursor)
        except ValueError as exc:
            QMessageBox.information(self, "无法拆分", str(exc))
        self.refresh_fragments()

    def selected_fragment_ids(self) -> list[int]:
        ids = []
        for index in self.table.selectionModel().selectedRows():
            fragment = self.model.fragment_at(index.row())
            if fragment:
                ids.append(fragment.id)
        return ids or ([self.current_fragment_id] if self.current_fragment_id else [])

    def batch_status(self, status: str) -> None:
        ids = self.selected_fragment_ids()
        if ids:
            self._start_batch("status", ids, status)

    def discard_selected_with_confirmation(self) -> None:
        fragment_ids = self.selected_fragment_ids()
        if not fragment_ids:
            return
        if QMessageBox.question(
            self,
            "放弃候选片段",
            f"确定放弃选中的 {len(fragment_ids)} 个候选片段吗？原始笔记不会删除。",
        ) == QMessageBox.StandardButton.Yes:
            self._start_batch("status", fragment_ids, "discarded")

    def batch_summary(self) -> None:
        if not self.summary.is_configured:
            if QMessageBox.question(
                self, "尚未配置 Gemini API",
                "请前往 Settings → AI / Gemini 填写 API Key 并选择模型。\n\n现在打开 AI 设置吗？"
            ) == QMessageBox.StandardButton.Yes:
                self.settings_requested.emit()
            return
        self.runner.enqueue_fragment_summaries(self.selected_fragment_ids())

    def batch_to_inbox(self) -> None:
        ids = self.selected_fragment_ids()
        if ids:
            self._start_batch("inbox", ids)

    def batch_to_idea(self) -> None:
        ids = self.selected_fragment_ids()
        if ids:
            self._start_batch("idea", ids)

    def _start_batch(self, operation: str, fragment_ids: list[int], status: str | None = None) -> None:
        self._set_batch_buttons_enabled(False)
        self.segmentation_status_label.setText(f"正在批量处理 {len(fragment_ids)} 个候选片段…")
        document_id = self.current_document_id
        def work():
            try:
                if operation == "status":
                    count = self.fragments.set_review_status_many(fragment_ids, status or "pending")
                    result = (operation, count, [], document_id, None)
                elif operation == "inbox":
                    rows = self.fragments.convert_many_to_inbox(fragment_ids)
                    result = (operation, len(rows), [row.id for row in rows], document_id, None)
                else:
                    rows = self.fragments.convert_many_to_idea(fragment_ids)
                    result = (operation, len(rows), [row.id for row in rows], document_id, None)
                self.batch_finished.emit(result)
            except Exception as exc:
                self.batch_finished.emit((operation, 0, [], document_id, exc))
        QThreadPool.globalInstance().start(work)

    def _batch_finished(self, result) -> None:
        operation, count, created_ids, document_id, error = result
        self._set_batch_buttons_enabled(True)
        if error:
            QMessageBox.warning(self, "批量操作失败", str(error))
        elif operation == "inbox":
            QMessageBox.information(self, "转换完成", f"已新建 {count} 条 Inbox 记录。")
            if count == 1: self.inbox_open_requested.emit(created_ids[0])
        elif operation == "idea":
            QMessageBox.information(self, "转换完成", f"已新建 {count} 条 Idea。")
            if count == 1: self.idea_open_requested.emit(created_ids[0])
        if not error and document_id:
            all_fragments = self.fragments.list_fragments(document_id, include_hidden=True)
            terminal = {
                "accepted", "discarded", "merged", "superseded", "converted",
                "converted_to_inbox", "converted_to_idea", "converted_to_both",
            }
            if all_fragments and all(item.review_status in terminal for item in all_fragments):
                self.documents.set_status(document_id, "reviewed")
        if document_id == self.current_document_id:
            self.refresh_fragments()
        self.refresh_documents()

    def _set_batch_buttons_enabled(self, enabled: bool) -> None:
        for button in (
            self.batch_accept_button, self.batch_summary_button, self.batch_inbox_button,
            self.batch_idea_button, self.batch_discard_button,
        ):
            button.setEnabled(enabled)

    def _document_selected(self, index: int) -> None:
        document_id = self.document_combo.itemData(index)
        if document_id:
            self.load_document(document_id)

    def _fragment_selected(self, _selected: QItemSelection, _deselected: QItemSelection) -> None:
        rows = self.table.selectionModel().selectedRows()
        fragment = self.model.fragment_at(rows[0].row()) if rows else None
        if fragment:
            self.show_fragment(fragment.id)

    def _job_changed(self, _job_id: int, _target_id: int) -> None:
        self.refresh_fragments()
        job = self.runner.job_service.get(_job_id)
        if (
            job and job.job_type == "note_segmentation" and job.target_id == self.current_document_id
            and job.status == "failed"
        ):
            self.segmentation_status_label.setText(f"AI 识别失败：{job.error_message or '未知错误'} · 旧候选片段已保留")

    def _confirm_regeneration(self, method: str) -> bool:
        count = len(self.fragments.list_fragments(self.current_document_id)) if self.current_document_id else 0
        converted = self.fragments.has_converted_content(self.current_document_id) if self.current_document_id else False
        message = (
            f"当前有 {count} 个待审核候选片段。\n\n"
            f"{method} 重新生成会替换尚未转换的候选片段，并从 1 重新编号。\n"
            "已经移入收件箱或转为正式点子的内容会保留，原始笔记不会修改。\n"
        )
        if converted:
            message += "\n当前原始笔记已经存在转换后的内容，其来源关系将继续保留。\n"
        message += "\n是否继续？"
        return QMessageBox.question(
            self, "重新生成候选片段", message,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) == QMessageBox.StandardButton.Yes

    def _update_action_state(self) -> None:
        is_saved = self.current_document_id is not None
        batch = self.fragments.current_batch(self.current_document_id) if is_saved else None
        fragments = self.fragments.list_fragments(self.current_document_id) if is_saved else []
        active_job = (
            self.runner.job_service.active_for_target("note_segmentation", self.current_document_id)
            if is_saved else None
        )
        self.save_button.setVisible(not is_saved)
        self.save_split_button.setVisible(not is_saved)
        self.continue_button.setVisible(bool(is_saved and batch and fragments))
        self.rule_button.setVisible(is_saved)
        self.ai_button.setVisible(is_saved)
        if batch:
            self.rule_button.setText("重新生成候选片段")
            self.ai_button.setText("AI 重新识别片段")
        else:
            self.rule_button.setText("生成候选片段")
            self.ai_button.setText("AI 辅助识别片段")
        enabled = active_job is None
        self.rule_button.setEnabled(enabled)
        self.ai_button.setEnabled(enabled)
        self.save_split_button.setEnabled(enabled)
        if not is_saved:
            self.segmentation_status_label.setText("状态：尚未保存为原始笔记")
            return
        converted = self.fragments.has_converted_content(self.current_document_id)
        if active_job:
            self.segmentation_status_label.setText("状态：正在生成候选片段，请稍候…")
        elif batch:
            created = batch.created_at.astimezone().strftime("%Y-%m-%d %H:%M")
            method = {"rule": "本地规则", "ai": "AI", "legacy": "旧版数据"}.get(batch.method, batch.method)
            self.segmentation_status_label.setText(
                f"状态：已保存 · 当前 {len(fragments)} 个候选片段 · {method} · {created}"
                + (" · 已存在转换内容" if converted else "")
            )
        else:
            self.segmentation_status_label.setText("状态：原始笔记已保存 · 尚未生成候选片段")

    def _update_stats(self) -> None:
        text = self.raw_edit.toPlainText()
        paragraphs = len([part for part in text.replace("\r", "").split("\n\n") if part.strip()])
        self.stats_label.setText(f"{len(text)} 字符 · {paragraphs} 段落")

    def _clear_fragment(self) -> None:
        self.current_fragment_id = None
        for editor in (
            self.fragment_title, self.fragment_raw, self.fragment_context,
            self.fragment_edited, self.fragment_summary,
        ):
            editor.clear()
        self.review_status.setText("—")
        self.duplicate_label.clear()
        self._set_fragment_enabled(False)

    def _set_fragment_enabled(self, enabled: bool) -> None:
        for widget in (
            self.fragment_title, self.fragment_type, self.fragment_edited, self.fragment_summary,
            self.fragment_save, self.accept_button, self.discard_button, self.restore_button,
            self.merge_up, self.merge_down, self.split_button,
        ):
            widget.setEnabled(enabled)
