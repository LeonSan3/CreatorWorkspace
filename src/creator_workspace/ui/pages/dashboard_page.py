from PySide6.QtWidgets import QGridLayout, QGroupBox, QLabel, QVBoxLayout, QWidget

from creator_workspace.services.inbox_service import InboxService


class DashboardPage(QWidget):
    def __init__(self, inbox_service: InboxService):
        super().__init__()
        self.inbox_service = inbox_service
        layout = QVBoxLayout(self)
        title = QLabel("Dashboard")
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        grid = QGridLayout()
        self.unprocessed = self._card("未处理 Inbox", "0")
        self.pending = self._card("等待转写", "0")
        self.failed = self._card("转写失败", "0")
        self.projects = self._card("进行中项目", "0")
        for index, card in enumerate((self.unprocessed, self.pending, self.failed, self.projects)):
            grid.addWidget(card, index // 2, index % 2)
        layout.addLayout(grid)
        layout.addStretch()

    @staticmethod
    def _card(label: str, value: str) -> QGroupBox:
        card = QGroupBox(label)
        card.setProperty("card", True)
        inner = QVBoxLayout(card)
        number = QLabel(value)
        number.setObjectName("metric")
        inner.addWidget(number)
        return card

    def refresh(self) -> None:
        items = self.inbox_service.list_items()
        values = (
            sum(item.status == "unprocessed" for item in items),
            sum(item.transcription_status in {"queued", "running"} for item in items),
            sum(item.transcription_status == "failed" for item in items),
        )
        for card, value in zip((self.unprocessed, self.pending, self.failed), values):
            card.findChild(QLabel, "metric").setText(str(value))
