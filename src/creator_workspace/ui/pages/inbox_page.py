from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QItemSelection, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QInputDialog,
    QComboBox,
    QLineEdit,
    QLabel,
    QMessageBox,
    QPushButton,
    QSlider,
    QStyle,
    QSplitter,
    QTabWidget,
    QTableView,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from creator_workspace.services.idea_service import IdeaService
from creator_workspace.services.inbox_service import InboxService
from creator_workspace.services.job_service import JobService
from creator_workspace.services.summary_service import SummaryService
from creator_workspace.ui.models import InboxTableModel
from creator_workspace.ui.widgets import vertical_text_splitter
from creator_workspace.workers.workflow_runner import WorkflowRunner


class SeekSlider(QSlider):
    seek_requested = Signal(int)
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            value = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(), int(event.position().x()), max(1, self.width()))
            self.setValue(value); self.seek_requested.emit(value); event.accept(); return
        super().mousePressEvent(event)


class InboxPage(QWidget):
    changed = Signal()
    idea_open_requested = Signal(int)
    source_open_requested = Signal(int, int)
    settings_requested = Signal()

    def __init__(
        self,
        service: InboxService,
        job_service: JobService,
        idea_service: IdeaService,
        summary_service: SummaryService,
        runner: WorkflowRunner,
        search_service=None,
    ):
        super().__init__()
        self.service = service
        self.job_service = job_service
        self.idea_service = idea_service
        self.summary_service = summary_service
        self.runner = runner
        self.search_service = search_service
        self.current_item_id: int | None = None
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(0.7)

        root = QVBoxLayout(self)
        header = QHBoxLayout()
        title = QLabel("Inbox")
        title.setObjectName("pageTitle")
        header.addWidget(title)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("搜索标题、文字、转录、摘要或文件名")
        self.search_edit.setClearButtonEnabled(True)
        self.type_filter = QComboBox()
        for label, value in (("全部类型", ""), ("文字", "text"), ("音频", "audio"), ("图片", "image"), ("附件", "attachment")):
            self.type_filter.addItem(label, value)
        self.status_filter = QComboBox()
        for label, value in (("全部状态", ""), ("只看待处理", "unprocessed"), ("已归档", "archived"), ("已转 Idea", "converted_to_idea")):
            self.status_filter.addItem(label, value)
        self.status_filter.setCurrentIndex(self.status_filter.findData("unprocessed"))
        self.sort_filter = QComboBox()
        for label, value in (("最近更新", "updated"), ("类型", "type"), ("标题", "title"), ("处理状态", "status"), ("转写状态", "transcription")):
            self.sort_filter.addItem(label, value)
        header.addWidget(self.search_edit, 1); header.addWidget(self.type_filter); header.addWidget(self.status_filter); header.addWidget(self.sort_filter)
        add_text = QPushButton("新建文本")
        add_audio = QPushButton("导入音频")
        self.import_folder_button = QPushButton("批量导入文件夹")
        batch = QPushButton("批量转写")
        refresh = QPushButton("刷新")
        root.addLayout(header)
        import_actions = QHBoxLayout()
        import_actions.addStretch()
        for button in (add_text, add_audio, self.import_folder_button, batch, refresh):
            import_actions.addWidget(button)
        root.addLayout(import_actions)

        splitter = QSplitter()
        self.table = QTableView()
        self.model = InboxTableModel()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setStretchLastSection(True)
        splitter.addWidget(self.table)

        details = QWidget()
        details_layout = QVBoxLayout(details)
        self.detail_title = QLabel("选择一条记录")
        self.detail_title.setObjectName("detailTitle")
        details_layout.addWidget(self.detail_title)
        form = QFormLayout()
        self.detail_type = QLabel("—")
        self.detail_status = QLabel("—")
        self.transcription_status = QLabel("—")
        self.analysis_status = QLabel("—")
        form.addRow("类型", self.detail_type)
        form.addRow("处理状态", self.detail_status)
        form.addRow("转写状态", self.transcription_status)
        form.addRow("摘要状态", self.analysis_status)
        details_layout.addLayout(form)

        self.audio_panel = QWidget()
        audio_row = QHBoxLayout(self.audio_panel)
        audio_row.setContentsMargins(0, 0, 0, 0)
        self.play_button = QPushButton("播放/暂停")
        self.stop_button = QPushButton("停止")
        self.audio_slider = SeekSlider(Qt.Orientation.Horizontal)
        self.audio_time = QLabel("00:00 / 00:00")
        self.open_file_button = QPushButton("打开位置")
        self.system_player_button = QPushButton("用系统播放器打开")
        for widget in (self.play_button, self.stop_button, self.audio_slider, self.audio_time, self.open_file_button, self.system_player_button):
            audio_row.addWidget(widget)
        audio_row.setStretch(2, 1)
        details_layout.addWidget(self.audio_panel)

        tabs = QTabWidget()
        transcript_tab = QWidget()
        transcript_layout = QVBoxLayout(transcript_tab)
        self.raw_transcript = QTextEdit()
        self.raw_transcript.setReadOnly(True)
        self.edited_transcript = QTextEdit()
        self.transcript_splitter = vertical_text_splitter(
            [("AI 原始转录（只读）", self.raw_transcript), ("当前编辑稿", self.edited_transcript)],
            [260, 300],
        )
        transcript_layout.addWidget(self.transcript_splitter, 1)
        transcript_buttons = QHBoxLayout()
        self.save_transcript_button = QPushButton("保存修改")
        self.restore_transcript_button = QPushButton("恢复原始")
        self.copy_transcript_button = QPushButton("复制全文")
        for button in (self.save_transcript_button, self.restore_transcript_button, self.copy_transcript_button):
            transcript_buttons.addWidget(button)
        transcript_layout.addLayout(transcript_buttons)
        tabs.addTab(transcript_tab, "转录")

        summary_tab = QWidget()
        summary_layout = QVBoxLayout(summary_tab)
        self.summary_edit = QTextEdit()
        self.summary_edit.setPlaceholderText("AI 未配置时可在这里手动填写简短摘要")
        summary_layout.addWidget(self.summary_edit)
        summary_buttons = QHBoxLayout()
        self.save_summary_button = QPushButton("保存摘要")
        self.generate_summary_button = QPushButton("生成/重新生成")
        summary_buttons.addWidget(self.save_summary_button)
        summary_buttons.addWidget(self.generate_summary_button)
        summary_layout.addLayout(summary_buttons)
        tabs.addTab(summary_tab, "摘要")
        details_layout.addWidget(tabs)

        primary_action_row = QHBoxLayout()
        secondary_action_row = QHBoxLayout()
        self.transcribe_button = QPushButton("开始转写")
        self.retranscribe_button = QPushButton("重新转写")
        self.cancel_button = QPushButton("取消转写")
        self.idea_button = QPushButton("转为 Idea")
        self.source_button = QPushButton("打开来源笔记")
        self.archive_button = QPushButton("归档")
        self.delete_button = QPushButton("删除选中")
        for button in (
            self.transcribe_button,
            self.retranscribe_button,
            self.cancel_button,
            self.idea_button,
        ):
            primary_action_row.addWidget(button)
        for button in (
            self.source_button,
            self.archive_button,
            self.delete_button,
        ):
            secondary_action_row.addWidget(button)
        details_layout.addLayout(primary_action_row)
        details_layout.addLayout(secondary_action_row)
        splitter.addWidget(details)
        splitter.setChildrenCollapsible(False)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([720, 560])
        root.addWidget(splitter, 1)

        add_text.clicked.connect(self.create_text)
        add_audio.clicked.connect(self.import_audio)
        self.import_folder_button.clicked.connect(self.import_folder)
        batch.clicked.connect(self.batch_transcribe)
        refresh.clicked.connect(self.refresh)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        self.play_button.clicked.connect(self._toggle_playback)
        self.stop_button.clicked.connect(self.player.stop)
        self.open_file_button.clicked.connect(self._open_file_location)
        self.system_player_button.clicked.connect(self._open_in_system_player)
        self.audio_slider.seek_requested.connect(self.player.setPosition)
        self.audio_slider.sliderMoved.connect(self.player.setPosition)
        self.audio_slider.sliderReleased.connect(lambda: self.player.setPosition(self.audio_slider.value()))
        self.player.positionChanged.connect(self._media_position_changed)
        self.player.durationChanged.connect(self._media_duration_changed)
        self.save_transcript_button.clicked.connect(self.save_transcript)
        self.restore_transcript_button.clicked.connect(self.restore_transcript)
        self.copy_transcript_button.clicked.connect(self.copy_transcript)
        self.save_summary_button.clicked.connect(self.save_summary)
        self.generate_summary_button.clicked.connect(self.generate_summary)
        self.transcribe_button.clicked.connect(lambda: self.start_transcription(False))
        self.retranscribe_button.clicked.connect(lambda: self.start_transcription(True))
        self.cancel_button.clicked.connect(self.cancel_transcription)
        self.idea_button.clicked.connect(self.convert_to_idea)
        self.source_button.clicked.connect(self.open_source_note)
        self.archive_button.clicked.connect(self.archive_current)
        self.delete_button.clicked.connect(self.delete_current)
        self.runner.changed.connect(self._runner_changed)
        self.search_edit.textChanged.connect(self.refresh)
        self.type_filter.currentIndexChanged.connect(self.refresh)
        self.status_filter.currentIndexChanged.connect(self.refresh)
        self.sort_filter.currentIndexChanged.connect(self.refresh)
        self._clear_detail()
        self._install_shortcuts()
        self.refresh()

    def _install_shortcuts(self) -> None:
        self._shortcuts = []
        delete = QShortcut(QKeySequence(Qt.Key.Key_Delete), self.table)
        delete.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        delete.activated.connect(self.delete_current)
        enter = QShortcut(QKeySequence(Qt.Key.Key_Return), self.table)
        enter.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        enter.activated.connect(self.edited_transcript.setFocus)
        space = QShortcut(QKeySequence(Qt.Key.Key_Space), self.table)
        space.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        space.activated.connect(self._toggle_playback)
        transcribe = QShortcut(QKeySequence("Ctrl+T"), self)
        transcribe.activated.connect(lambda: self.start_transcription(False))
        self._shortcuts.extend((delete, enter, space, transcribe))

    def refresh(self) -> None:
        selected_id = self.current_item_id
        jobs = self.job_service.list_jobs()
        progresses = {
            job.target_id: job.progress
            for job in jobs
            if job.target_type == "inbox_item" and job.target_id and job.status in {"queued", "running"}
        }
        self.model.set_progresses(progresses)
        items = self.service.list_items()
        query = self.search_edit.text().strip()
        if query and self.search_service:
            ids = {result.entity_id for result in self.search_service.search(query, {"inbox"}).items}
            items = [item for item in items if item.id in ids]
        content_type, status = self.type_filter.currentData(), self.status_filter.currentData()
        if content_type: items = [item for item in items if item.content_type == content_type]
        if status: items = [item for item in items if item.status == status]
        sort_mode = self.sort_filter.currentData()
        if sort_mode == "type":
            items.sort(key=lambda item: (item.content_type or "", (item.title or "").casefold()))
        elif sort_mode == "title":
            items.sort(key=lambda item: (item.title or "").casefold())
        elif sort_mode == "status":
            items.sort(key=lambda item: (item.status or "", (item.title or "").casefold()))
        elif sort_mode == "transcription":
            items.sort(key=lambda item: (item.transcription_status or "", (item.title or "").casefold()))
        self.model.replace(items)
        self.table.resizeColumnsToContents()
        if selected_id is not None:
            self.show_item(selected_id)

    def show_item(self, item_id: int) -> None:
        item = self.service.get(item_id)
        if item is None or item.status == "deleted":
            self._clear_detail()
            return
        self.current_item_id = item.id
        self.detail_title.setText(item.title)
        self.detail_type.setText(item.content_type)
        self.detail_status.setText(self.model._status(item.status))
        self.transcription_status.setText(self._transcription_label(item))
        self.analysis_status.setText(item.analysis_status)
        self.raw_transcript.setPlainText(item.transcript_raw or item.transcript or item.raw_text or "")
        self.edited_transcript.setPlainText(item.effective_transcript or item.raw_text or "")
        self.summary_edit.setPlainText(item.summary or "")
        audio_exists = bool(item.audio_path and Path(item.audio_path).is_file())
        self.audio_panel.setVisible(item.content_type == "audio")
        for widget in (self.play_button, self.stop_button, self.audio_slider, self.open_file_button, self.system_player_button):
            widget.setEnabled(audio_exists)
        if audio_exists:
            if self.player.source().toLocalFile() != item.audio_path:
                self.player.setSource(QUrl.fromLocalFile(item.audio_path))
        else:
            self.player.setSource(QUrl())
        running = item.transcription_status in {"queued", "running"}
        has_transcript = bool(item.effective_transcript or item.raw_text)
        self.transcribe_button.setEnabled(item.content_type == "audio" and audio_exists and item.transcription_status not in {"queued", "running", "completed"})
        self.retranscribe_button.setEnabled(item.content_type == "audio" and audio_exists and item.transcription_status == "completed")
        self.cancel_button.setEnabled(running)
        self.generate_summary_button.setEnabled(has_transcript and item.analysis_status not in {"queued", "running"})
        self.save_transcript_button.setEnabled(has_transcript)
        self.restore_transcript_button.setEnabled(bool(item.transcript_raw and item.transcript_edited is not None))
        self.copy_transcript_button.setEnabled(has_transcript)
        self.save_summary_button.setEnabled(True)
        self.idea_button.setEnabled(True)
        self.source_button.setEnabled(bool(item.source_document_id and item.source_fragment_id))
        self.archive_button.setEnabled(item.status != "archived")
        self.delete_button.setEnabled(True)

    def create_text(self) -> None:
        text, accepted = QInputDialog.getMultiLineText(self, "新建文本", "记录你的想法：")
        if not accepted or not text.strip():
            return
        title, accepted = QInputDialog.getText(self, "标题", "标题（可留空自动生成）：")
        if accepted:
            item = self.service.create_text(title, text)
            self.refresh()
            self.show_item(item.id)
            self.changed.emit()

    def import_audio(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "导入音频", "", "音频 (*.mp3 *.wav *.m4a *.flac *.aac *.ogg *.opus *.wma);;所有文件 (*)"
        )
        if not path:
            return
        try:
            item = self.service.import_audio(Path(path), copy_file=True)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "导入失败", str(exc))
            return
        self.refresh()
        self.show_item(item.id)
        self.changed.emit()

    def import_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "批量导入文件夹")
        if not folder:
            return
        result = self.service.import_folder(Path(folder), recursive=True, copy_audio=True)
        self.refresh()
        self.changed.emit()
        details = f"已导入 {len(result.imported_ids)} 项（音频 {result.audio_count}、文本 {result.text_count}）；跳过 {len(result.skipped)} 个不支持或为空的文件。"
        if result.errors:
            details += "\n\n失败：\n" + "\n".join(result.errors[:10])
            if len(result.errors) > 10:
                details += f"\n……另有 {len(result.errors) - 10} 项"
        QMessageBox.information(self, "批量导入完成", details)

    def batch_transcribe(self) -> None:
        queued = 0
        for row in self.table.selectionModel().selectedRows():
            item = self.model.item_at(row.row())
            if item and self.runner.enqueue_transcription(item.id) is not None:
                queued += 1
        QMessageBox.information(self, "批量转写", f"已提交或保留 {queued} 个音频任务。")
        self.refresh()

    def start_transcription(self, force: bool) -> None:
        if self.current_item_id is None:
            return
        if force and QMessageBox.question(self, "重新转写", "重新转写会替换 AI 原始转录，并清空当前编辑稿。继续吗？") != QMessageBox.StandardButton.Yes:
            return
        self.runner.enqueue_transcription(self.current_item_id, force=force)
        self.refresh()

    def cancel_transcription(self) -> None:
        if self.current_item_id is None:
            return
        job = self.job_service.active_for_target("transcription", self.current_item_id)
        if job:
            self.runner.request_cancel(job.id)
            self.refresh()

    def save_transcript(self) -> None:
        if self.current_item_id is not None:
            self.service.save_edited_transcript(self.current_item_id, self.edited_transcript.toPlainText())
            self.show_item(self.current_item_id)

    def restore_transcript(self) -> None:
        if self.current_item_id is not None:
            self.service.restore_original_transcript(self.current_item_id)
            self.show_item(self.current_item_id)

    def copy_transcript(self) -> None:
        QApplication.clipboard().setText(self.edited_transcript.toPlainText())

    def save_summary(self) -> None:
        if self.current_item_id is not None:
            self.service.save_summary(self.current_item_id, self.summary_edit.toPlainText())
            self.show_item(self.current_item_id)

    def generate_summary(self) -> None:
        if self.current_item_id is None:
            return
        if not self.summary_service.is_configured:
            if QMessageBox.question(
                self, "尚未配置 Gemini API",
                "请前往 Settings → AI / Gemini 填写 API Key 并选择模型。\n\n现在打开 AI 设置吗？"
            ) == QMessageBox.StandardButton.Yes:
                self.settings_requested.emit()
            return
        item = self.service.get(self.current_item_id)
        if item and item.summary and QMessageBox.question(self, "重新生成摘要", "现有摘要会被替换。继续吗？") != QMessageBox.StandardButton.Yes:
            return
        self.runner.enqueue_summary(self.current_item_id)
        self.refresh()

    def convert_to_idea(self) -> None:
        if self.current_item_id is None:
            return
        idea, _created = self.idea_service.convert_from_inbox(self.current_item_id)
        self.refresh()
        self.changed.emit()
        self.idea_open_requested.emit(idea.id)

    def open_source_note(self) -> None:
        item = self.service.get(self.current_item_id) if self.current_item_id else None
        if item and item.source_document_id and item.source_fragment_id:
            self.source_open_requested.emit(item.source_document_id, item.source_fragment_id)

    def archive_current(self) -> None:
        if self.current_item_id is not None:
            self.service.archive(self.current_item_id)
            self.refresh()
            self.changed.emit()

    def delete_current(self) -> None:
        rows = self.table.selectionModel().selectedRows()
        item_ids = [item.id for row in rows if (item := self.model.item_at(row.row()))]
        if not item_ids and self.current_item_id is not None:
            item_ids = [self.current_item_id]
        if not item_ids:
            return
        if QMessageBox.question(self, "确认删除", f"将删除选中的 {len(item_ids)} 条软件记录；原始媒体文件会保留。继续吗？") == QMessageBox.StandardButton.Yes:
            self.service.delete_many(item_ids)
            self._clear_detail()
            self.refresh()
            self.changed.emit()

    def _selection_changed(self, _selected: QItemSelection, _deselected: QItemSelection) -> None:
        rows = self.table.selectionModel().selectedRows()
        item = self.model.item_at(rows[0].row()) if rows else None
        if item:
            self.show_item(item.id)

    def _runner_changed(self, _job_id: int, inbox_item_id: int) -> None:
        self.refresh()
        if self.current_item_id == inbox_item_id:
            self.show_item(inbox_item_id)
        self.changed.emit()

    def _toggle_playback(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _open_file_location(self) -> None:
        item = self.service.get(self.current_item_id) if self.current_item_id else None
        if item and item.audio_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(item.audio_path).parent)))

    def _open_in_system_player(self) -> None:
        item = self.service.get(self.current_item_id) if self.current_item_id else None
        if item and item.audio_path:
            QDesktopServices.openUrl(QUrl.fromLocalFile(item.audio_path))

    def _media_position_changed(self, position: int) -> None:
        if not self.audio_slider.isSliderDown():
            self.audio_slider.setValue(position)
        self.audio_time.setText(f"{self._clock(position)} / {self._clock(self.player.duration())}")

    def _media_duration_changed(self, duration: int) -> None:
        self.audio_slider.setRange(0, duration)
        self._media_position_changed(self.player.position())

    @staticmethod
    def _clock(milliseconds: int) -> str:
        seconds = max(0, milliseconds // 1000)
        return f"{seconds // 60:02d}:{seconds % 60:02d}"

    @staticmethod
    def _transcription_label(item) -> str:
        if item.transcription_status == "running" and item.transcription_error:
            return f"失败：{item.transcription_error}"
        return item.transcription_status + (f" · {item.transcription_error}" if item.transcription_error else "")

    def _clear_detail(self) -> None:
        self.current_item_id = None
        self.player.stop()
        self.player.setSource(QUrl())
        self.audio_panel.setVisible(False)
        self.detail_title.setText("选择一条记录")
        for label in (self.detail_type, self.detail_status, self.transcription_status, self.analysis_status):
            label.setText("—")
        self.raw_transcript.clear()
        self.edited_transcript.clear()
        self.summary_edit.clear()
        self.audio_time.setText("00:00 / 00:00")
        for button in (
            self.play_button, self.stop_button, self.open_file_button, self.system_player_button, self.transcribe_button,
            self.retranscribe_button, self.cancel_button, self.idea_button, self.archive_button,
            self.source_button, self.delete_button, self.save_transcript_button, self.restore_transcript_button,
            self.copy_transcript_button, self.generate_summary_button,
        ):
            button.setEnabled(False)
