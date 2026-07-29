from PySide6.QtCore import QItemSelection, QTimer, Signal
from PySide6.QtWidgets import QAbstractItemView, QHBoxLayout, QLabel, QPushButton, QTableView, QVBoxLayout, QWidget

from creator_workspace.services.job_service import JobService
from creator_workspace.ui.models import JobsTableModel
from creator_workspace.workers.workflow_runner import WorkflowRunner


class JobsPage(QWidget):
    inbox_open_requested = Signal(int)

    def __init__(self, service: JobService, runner: WorkflowRunner):
        super().__init__()
        self.service = service
        self.runner = runner
        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        title = QLabel("Background Jobs")
        title.setObjectName("pageTitle")
        header.addWidget(title)
        header.addStretch()
        self.cancel_button = QPushButton("取消")
        self.retry_button = QPushButton("重试")
        self.open_button = QPushButton("打开 Inbox")
        for button in (self.cancel_button, self.retry_button, self.open_button):
            header.addWidget(button)
        layout.addLayout(header)
        self.table = QTableView()
        self.model = JobsTableModel()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.cancel_button.clicked.connect(self.cancel_selected)
        self.retry_button.clicked.connect(self.retry_selected)
        self.open_button.clicked.connect(self.open_selected)
        self.table.selectionModel().selectionChanged.connect(self._selection_changed)
        runner.changed.connect(lambda _job, _item: self.refresh())
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.refresh)
        self.timer.start()
        self._selection_changed(None, None)
        self.refresh()

    def selected_job(self):
        rows = self.table.selectionModel().selectedRows()
        return self.model.job_at(rows[0].row()) if rows else None

    def cancel_selected(self) -> None:
        job = self.selected_job()
        if job and job.status in {"queued", "running"}:
            self.runner.request_cancel(job.id)

    def retry_selected(self) -> None:
        job = self.selected_job()
        if job and job.status in {"failed", "cancelled", "interrupted"}:
            self.runner.retry(job.id)

    def open_selected(self) -> None:
        job = self.selected_job()
        if job and job.target_type == "inbox_item" and job.target_id:
            self.inbox_open_requested.emit(job.target_id)

    def refresh(self) -> None:
        selected_id = self.selected_job().id if self.selected_job() else None
        self.model.replace(self.service.list_jobs())
        self.table.resizeColumnsToContents()
        if selected_id:
            for row, job in enumerate(self.model.jobs):
                if job.id == selected_id:
                    self.table.selectRow(row)
                    break
        self._selection_changed(None, None)

    def _selection_changed(self, _selected: QItemSelection | None, _deselected: QItemSelection | None) -> None:
        job = self.selected_job()
        self.cancel_button.setEnabled(bool(job and job.status in {"queued", "running"}))
        self.retry_button.setEnabled(bool(job and job.status in {"failed", "cancelled", "interrupted"}))
        self.open_button.setEnabled(bool(job and job.target_type == "inbox_item" and job.target_id))

