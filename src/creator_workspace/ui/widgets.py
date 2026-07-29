from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QSplitter, QVBoxLayout, QWidget


def labeled_text_panel(label: str, editor) -> QWidget:
    panel = QWidget()
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(3)
    layout.addWidget(QLabel(label))
    layout.addWidget(editor, 1)
    return panel


def vertical_text_splitter(items: list[tuple[str, object]], sizes: list[int] | None = None) -> QSplitter:
    splitter = QSplitter(Qt.Orientation.Vertical)
    splitter.setChildrenCollapsible(False)
    splitter.setHandleWidth(7)
    for label, editor in items:
        splitter.addWidget(labeled_text_panel(label, editor))
    if sizes:
        splitter.setSizes(sizes)
    return splitter
