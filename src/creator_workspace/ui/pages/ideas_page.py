from __future__ import annotations

from PySide6.QtCore import QItemSelection, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QTableView,
    QTextEdit,
    QLineEdit,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

from creator_workspace.services.idea_service import IdeaService
from creator_workspace.services.fragment_service import FragmentService
from creator_workspace.ui.models import IdeasTableModel
from creator_workspace.ui.widgets import vertical_text_splitter


class IdeasPage(QWidget):
    source_open_requested = Signal(int)
    long_note_open_requested = Signal(int, int)

    def __init__(self, service: IdeaService, fragments: FragmentService | None = None, search_service=None):
        super().__init__()
        self.service = service
        self.fragments = fragments
        self.search_service = search_service
        self.current_idea_id: int | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 12)
        layout.setSpacing(6)
        toolbar = QHBoxLayout()
        title = QLabel("Ideas")
        self.title_label = title
        title.setObjectName("pageTitle")
        title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        toolbar.addWidget(title)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索标题、正文或摘要")
        self.search_edit.setClearButtonEnabled(True)
        self.status_filter = QComboBox()
        for label, value in (("全部状态", ""), ("活跃", "active"), ("归档", "archived")):
            self.status_filter.addItem(label, value)
        self.source_filter = QComboBox()
        for label, value in (("全部来源", ""), ("Inbox", "inbox"), ("Long Notes", "fragment"), ("手动", "manual")):
            self.source_filter.addItem(label, value)
        self.sort_filter = QComboBox()
        for label, value in (("最近更新", "updated"), ("最近创建", "created"), ("标题", "title"), ("来源类型", "source")):
            self.sort_filter.addItem(label, value)
        toolbar.addWidget(self.search_edit, 1); toolbar.addWidget(self.status_filter); toolbar.addWidget(self.source_filter); toolbar.addWidget(self.sort_filter)
        toolbar.addStretch()
        self.count_label = QLabel("0 个点子")
        self.count_label.setProperty("role", "secondary")
        toolbar.addWidget(self.count_label)
        self.batch_delete_button = QPushButton("删除选中")
        self.batch_delete_button.setEnabled(False)
        toolbar.addWidget(self.batch_delete_button)
        layout.addLayout(toolbar)
        splitter = QSplitter()
        self.table = QTableView()
        self.model = IdeasTableModel()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in (2, 3, 4):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        splitter.addWidget(self.table)
        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.status_combo = QComboBox()
        self.status_combo.addItems(("active", "archived"))
        self.source_label = QLabel("—")
        form.addRow("标题", self.title_edit)
        form.addRow("状态", self.status_combo)
        form.addRow("来源", self.source_label)
        detail_layout.addLayout(form)
        self.content_edit = QTextEdit()
        self.summary_edit = QTextEdit()
        self.text_splitter = vertical_text_splitter(
            [("正文", self.content_edit), ("摘要", self.summary_edit)], [360, 180]
        )
        detail_layout.addWidget(self.text_splitter, 1)
        buttons = QHBoxLayout()
        self.save_button = QPushButton("保存")
        self.archive_button = QPushButton("归档")
        self.delete_button = QPushButton("删除选中")
        self.source_button = QPushButton("打开来源")
        for button in (self.save_button, self.archive_button, self.delete_button, self.source_button):
            buttons.addWidget(button)
        detail_layout.addLayout(buttons)
        splitter.addWidget(detail)
        splitter.setCollapsible(0, False)
        splitter.setCollapsible(1, False)
        splitter.setStretchFactor(0, 5)
        splitter.setStretchFactor(1, 6)
        splitter.setSizes([560, 640])
        layout.addWidget(splitter, 1)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        self.save_button.clicked.connect(self.save)
        self.archive_button.clicked.connect(self.archive)
        self.delete_button.clicked.connect(self.delete_selected)
        self.batch_delete_button.clicked.connect(self.delete_selected)
        self.source_button.clicked.connect(self.open_source)
        self.search_edit.textChanged.connect(self.refresh)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        self.source_filter.currentIndexChanged.connect(self.refresh)
        self.sort_filter.currentIndexChanged.connect(self.refresh)
        self._set_enabled(False)
        self._install_shortcuts()
        self.refresh()

    def _install_shortcuts(self) -> None:
        self._shortcuts = []
        delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table)
        delete.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete.activated.connect(self.delete_selected)
        enter = QShortcut(QKeySequence(Qt.Key.Key_Return), self.table)
        enter.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        enter.activated.connect(self.title_edit.setFocus)
        archive = QShortcut(QKeySequence("Ctrl+Shift+A"), self)
        archive.activated.connect(self.archive)
        self._shortcuts.extend((delete, enter, archive))

    def refresh(self) -> None:
        include_archived = self.status_filter.currentData() == "archived"
        ideas = self.service.list_ideas()
        query = self.search_edit.text().strip()
        if query and self.search_service:
            from creator_workspace.services.search_service import SearchFilters
            ids = {result.entity_id for result in self.search_service.search(query, {"idea"}, SearchFilters(include_archived=include_archived)).items}
            ideas = [idea for idea in ideas if idea.id in ids]
        status = self.status_filter.currentData()
        if status: ideas = [idea for idea in ideas if idea.status == status]
        source = self.source_filter.currentData()
        if source == "inbox": ideas = [idea for idea in ideas if idea.source_inbox_item_id]
        elif source == "fragment": ideas = [idea for idea in ideas if idea.source_fragment_id]
        elif source == "manual": ideas = [idea for idea in ideas if not idea.source_inbox_item_id and not idea.source_fragment_id]
        sort = self.sort_filter.currentData()
        if sort == "created": ideas.sort(key=lambda idea: idea.created_at, reverse=True)
        elif sort == "title": ideas.sort(key=lambda idea: idea.title.casefold())
        elif sort == "source": ideas.sort(key=lambda idea: (
            "inbox" if idea.source_inbox_item_id else "long_notes" if idea.source_fragment_id else "manual",
            idea.title.casefold(),
        ))
        self.model.replace(ideas)
        self.count_label.setText(f"{self.model.rowCount()} 个点子")
        self.table.resizeColumnsToContents()
        if self.current_idea_id is not None:
            self.show_idea(self.current_idea_id)

    def show_idea(self, idea_id: int) -> None:
        idea = self.service.get(idea_id)
        if idea is None or idea.status == "discarded":
            self._clear()
            return
        self.current_idea_id = idea.id
        self.title_edit.setText(idea.title)
        self.content_edit.setPlainText(idea.content or "")
        self.summary_edit.setPlainText(idea.summary or "")
        self.status_combo.setCurrentText(idea.status if idea.status in {"active", "archived"} else "active")
        if idea.source_fragment_id:
            source = f"长笔记片段 #{idea.source_fragment_id}"
        elif idea.source_inbox_item_id:
            source = f"Inbox #{idea.source_inbox_item_id}"
        else:
            source = "手动"
        self.source_label.setText(source)
        self.source_button.setEnabled(bool(idea.source_inbox_item_id or idea.source_fragment_id))
        self._set_enabled(True)

    def save(self) -> None:
        if self.current_idea_id is not None:
            self.service.update(
                self.current_idea_id,
                title=self.title_edit.text(),
                content=self.content_edit.toPlainText(),
                summary=self.summary_edit.toPlainText(),
                status=self.status_combo.currentText(),
            )
            self.refresh()

    def archive(self) -> None:
        if self.current_idea_id is not None:
            self.service.archive(self.current_idea_id)
            self.refresh()

    def selected_idea_ids(self) -> list[int]:
        ids = []
        for index in self.table.selectionModel().selectedRows():
            idea = self.model.idea_at(index.row())
            if idea:
                ids.append(idea.id)
        return ids or ([self.current_idea_id] if self.current_idea_id is not None else [])

    def delete_selected(self) -> None:
        idea_ids = self.selected_idea_ids()
        if not idea_ids:
            return
        noun = "这个点子" if len(idea_ids) == 1 else f"选中的 {len(idea_ids)} 个点子"
        if QMessageBox.question(
            self, "删除点子", f"确定删除{noun}吗？删除后将从当前列表中移除。"
        ) == QMessageBox.StandardButton.Yes:
            self.service.delete_many(idea_ids)
            self._clear()
            self.refresh()

    def open_source(self) -> None:
        idea = self.service.get(self.current_idea_id) if self.current_idea_id else None
        if idea and idea.source_fragment_id and self.fragments:
            fragment = self.fragments.get(idea.source_fragment_id)
            if fragment:
                self.long_note_open_requested.emit(fragment.source_document_id, fragment.id)
        elif idea and idea.source_inbox_item_id:
            self.source_open_requested.emit(idea.source_inbox_item_id)

    def _selection_changed(self, _selected: QItemSelection, _deselected: QItemSelection) -> None:
        rows = self.table.selectionModel().selectedRows()
        self.batch_delete_button.setEnabled(bool(rows))
        idea = self.model.idea_at(rows[0].row()) if rows else None
        if idea:
            self.show_idea(idea.id)

    def _clear(self) -> None:
        self.current_idea_id = None
        self.title_edit.clear()
        self.content_edit.clear()
        self.summary_edit.clear()
        self.source_label.setText("—")
        self.batch_delete_button.setEnabled(False)
        self._set_enabled(False)

    def _set_enabled(self, enabled: bool) -> None:
        for widget in (self.title_edit, self.content_edit, self.summary_edit, self.status_combo, self.save_button, self.archive_button, self.delete_button):
            widget.setEnabled(enabled)
        if not enabled:
            self.source_button.setEnabled(False)
