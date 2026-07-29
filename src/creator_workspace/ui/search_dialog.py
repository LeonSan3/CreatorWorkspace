from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QDialog, QTableWidget, QTableWidgetItem, QVBoxLayout


class SearchResultsDialog(QDialog):
    result_open_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("全局检索")
        self.resize(900, 520)
        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(("类型", "标题", "命中内容", "状态", "来源"))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table)
        self.results = []
        self.table.doubleClicked.connect(lambda _index: self.open_current())

    def set_results(self, results):
        self.results = list(results)
        self.table.setRowCount(len(self.results))
        labels = {"inbox":"Inbox", "idea":"Idea", "source_document":"原始笔记", "fragment":"候选片段"}
        for row, result in enumerate(self.results):
            values = (labels.get(result.entity_type, result.entity_type), result.title, result.snippet, result.status or "", result.source_label or "")
            for column, value in enumerate(values): self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        if self.results: self.table.selectRow(0)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.open_current(); return
        super().keyPressEvent(event)

    def open_current(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.results):
            self.result_open_requested.emit(self.results[row])
            self.accept()
