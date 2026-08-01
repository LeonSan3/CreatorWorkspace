from __future__ import annotations

from PySide6.QtCore import QAbstractTableModel, QModelIndex, Qt


class InboxTableModel(QAbstractTableModel):
    headers = ("标题", "类型", "时长", "创建时间", "转写", "摘要", "处理状态", "进度")

    def __init__(self, items: list | None = None):
        super().__init__()
        self.items = items or []
        self.progresses: dict[int, float] = {}

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.items)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        item = self.items[index.row()]
        values = (
            item.title,
            item.content_type,
            self._duration(item.audio_duration_seconds),
            item.created_at.astimezone().strftime("%Y-%m-%d %H:%M"),
            item.transcription_status,
            item.analysis_status,
            self._status(item.status),
            f"{self.progresses.get(item.id, 0):.0f}%" if item.id in self.progresses else "—",
        )
        return values[index.column()]

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]
        return None

    def replace(self, items: list) -> None:
        self.beginResetModel()
        self.items = items
        self.endResetModel()

    def set_progresses(self, progresses: dict[int, float]) -> None:
        self.progresses = progresses

    @staticmethod
    def _duration(seconds: float | None) -> str:
        if seconds is None:
            return "—"
        return f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"

    def item_at(self, row: int):
        return self.items[row] if 0 <= row < len(self.items) else None

    @staticmethod
    def _status(value: str) -> str:
        return {
            "unprocessed": "待处理",
            "converted_to_idea": "✓ 已转 Idea",
            "archived": "已归档",
            "deleted": "已删除",
        }.get(value, value)


class JobsTableModel(QAbstractTableModel):
    headers = ("ID", "任务类型", "目标", "状态", "进度", "开始时间", "完成时间", "错误")

    def __init__(self, jobs: list | None = None):
        super().__init__()
        self.jobs = jobs or []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.jobs)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        job = self.jobs[index.row()]
        status = "正在取消" if job.status == "running" and job.cancel_requested else job.status
        values = (
            job.id,
            job.job_type,
            f"{job.target_type}:{job.target_id or '-'}",
            status,
            f"{job.progress:.0f}%",
            self._time(job.started_at),
            self._time(job.finished_at),
            job.error_message or "",
        )
        return values[index.column()]

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]
        return None

    def replace(self, jobs: list) -> None:
        self.beginResetModel()
        self.jobs = jobs
        self.endResetModel()

    def job_at(self, row: int):
        return self.jobs[row] if 0 <= row < len(self.jobs) else None

    @staticmethod
    def _time(value) -> str:
        return value.astimezone().strftime("%m-%d %H:%M:%S") if value else "—"


class IdeasTableModel(QAbstractTableModel):
    headers = ("标题", "摘要", "状态", "更新时间", "来源")

    def __init__(self, ideas: list | None = None):
        super().__init__()
        self.ideas = ideas or []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.ideas)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        idea = self.ideas[index.row()]
        values = (
            idea.title,
            idea.summary or "",
            idea.status,
            idea.updated_at.astimezone().strftime("%Y-%m-%d %H:%M"),
            (
                f"长笔记片段 #{idea.source_fragment_id}"
                if idea.source_fragment_id
                else f"Inbox #{idea.source_inbox_item_id}"
                if idea.source_inbox_item_id
                else "手动"
            ),
        )
        return values[index.column()]

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]
        return None

    def replace(self, ideas: list) -> None:
        self.beginResetModel()
        self.ideas = ideas
        self.endResetModel()

    def idea_at(self, row: int):
        return self.ideas[row] if 0 <= row < len(self.ideas) else None


class FragmentTableModel(QAbstractTableModel):
    headers = ("顺序", "建议标题", "类型", "摘要", "审核状态", "字数")

    def __init__(self, fragments: list | None = None):
        super().__init__()
        self.fragments = fragments or []

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.fragments)

    def columnCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index: QModelIndex, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role != Qt.ItemDataRole.DisplayRole:
            return None
        fragment = self.fragments[index.row()]
        values = (
            fragment.sequence_number,
            fragment.suggested_title or "",
            fragment.fragment_type,
            fragment.summary or "",
            self._status(fragment.review_status),
            len(fragment.effective_text),
        )
        return values[index.column()]

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.headers[section]
        return None

    def replace(self, fragments: list) -> None:
        self.beginResetModel()
        self.fragments = fragments
        self.endResetModel()

    def fragment_at(self, row: int):
        return self.fragments[row] if 0 <= row < len(self.fragments) else None

    @staticmethod
    def _status(value: str) -> str:
        return {
            "pending": "待审核",
            "accepted": "已接受，待转化",
            "converted_to_inbox": "已转 Inbox",
            "converted_to_idea": "✓ 已转 Idea",
            "converted_to_both": "✓ 已转 Inbox + Idea",
            "discarded": "已放弃",
            "merged": "已合并",
            "superseded": "旧版本",
        }.get(value, value)
