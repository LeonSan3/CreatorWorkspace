from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from creator_workspace.services.app_setting_service import AppSettingService


@dataclass(frozen=True)
class ThemeColors:
    window_background: str
    panel_background: str
    elevated_background: str
    primary_text: str
    secondary_text: str
    border: str
    selection: str
    accent: str
    accent_hover: str
    success: str
    warning: str
    error: str
    disabled: str
    navigation: str


LIGHT = ThemeColors(
    "#f4f6f8", "#ffffff", "#ffffff", "#20252b", "#5f6b76", "#d6dde3",
    "#d8edf7", "#246b8e", "#1d5875", "#2e7d32", "#b26a00", "#b3261e",
    "#a8b1b9", "#17212b",
)
DARK = ThemeColors(
    "#15191d", "#1d2329", "#252c33", "#edf2f5", "#aeb9c2", "#3b4650",
    "#244d63", "#45a6d5", "#66b9df", "#62b66a", "#e0a33a", "#ef6b64",
    "#65717b", "#0e1317",
)


class ThemeManager(QObject):
    theme_changed = Signal(str)
    VALID_MODES = {"system", "light", "dark"}

    def __init__(self, application: QApplication, settings: AppSettingService):
        super().__init__(application)
        self.application = application
        self.settings = settings
        self.mode = self.settings.get("appearance.theme", "system") or "system"
        if self.mode not in self.VALID_MODES:
            self.mode = "system"
        style_hints = self.application.styleHints()
        if hasattr(style_hints, "colorSchemeChanged"):
            style_hints.colorSchemeChanged.connect(self._system_theme_changed)

    def apply(self) -> None:
        resolved = self.resolved_mode()
        colors = DARK if resolved == "dark" else LIGHT
        self.application.setPalette(self._palette(colors))
        self.application.setStyleSheet(self._stylesheet(colors))
        self.theme_changed.emit(resolved)

    def set_mode(self, mode: str) -> None:
        if mode not in self.VALID_MODES:
            raise ValueError(f"Unsupported theme mode: {mode}")
        self.mode = mode
        self.settings.set("appearance.theme", mode)
        self.apply()

    def resolved_mode(self) -> str:
        if self.mode != "system":
            return self.mode
        hints = self.application.styleHints()
        if hasattr(hints, "colorScheme"):
            return "dark" if hints.colorScheme() == Qt.ColorScheme.Dark else "light"
        return "dark" if self.application.palette().window().color().lightness() < 128 else "light"

    def _system_theme_changed(self, _scheme) -> None:
        if self.mode == "system":
            self.apply()

    @staticmethod
    def _palette(colors: ThemeColors) -> QPalette:
        palette = QPalette()
        palette.setColor(QPalette.ColorRole.Window, QColor(colors.window_background))
        palette.setColor(QPalette.ColorRole.WindowText, QColor(colors.primary_text))
        palette.setColor(QPalette.ColorRole.Base, QColor(colors.panel_background))
        palette.setColor(QPalette.ColorRole.AlternateBase, QColor(colors.elevated_background))
        palette.setColor(QPalette.ColorRole.Text, QColor(colors.primary_text))
        palette.setColor(QPalette.ColorRole.Button, QColor(colors.elevated_background))
        palette.setColor(QPalette.ColorRole.ButtonText, QColor(colors.primary_text))
        palette.setColor(QPalette.ColorRole.Highlight, QColor(colors.selection))
        palette.setColor(QPalette.ColorRole.HighlightedText, QColor(colors.primary_text))
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor(colors.disabled))
        palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(colors.disabled))
        return palette

    @staticmethod
    def _stylesheet(c: ThemeColors) -> str:
        return f"""
        QMainWindow, QWidget {{ background: {c.window_background}; color: {c.primary_text}; font-size: 14px; }}
        #topBar {{ background: {c.navigation}; border-bottom: 1px solid {c.border}; }}
        #brand {{ background: transparent; color: #ffffff; font-size: 17px; font-weight: 700; padding-right: 18px; }}
        #topNavigation {{ background: transparent; }}
        #topNavigation::tab {{ background: transparent; color: #c8d2da; border: 0; padding: 7px 12px; margin: 0 2px; }}
        #topNavigation::tab:hover {{ background: {c.border}; color: #ffffff; border-radius: 5px; }}
        #topNavigation::tab:selected {{ background: {c.accent}; color: #ffffff; border-radius: 5px; }}
        #secondaryButton {{ background: transparent; border-color: {c.border}; color: #dce5ed; }}
        #pageTitle {{ font-size: 20px; font-weight: 700; margin: 3px 2px; }}
        #detailTitle {{ font-size: 19px; font-weight: 600; }}
        #metric {{ font-size: 30px; font-weight: 700; color: {c.accent}; }}
        QGroupBox[card="true"] {{ background: {c.panel_background}; border: 1px solid {c.border}; border-radius: 8px; margin: 8px; padding: 16px; }}
        QGroupBox {{ border: 1px solid {c.border}; border-radius: 6px; margin-top: 10px; padding-top: 8px; }}
        QPushButton {{ background: {c.accent}; color: #ffffff; border: 1px solid {c.accent}; border-radius: 5px; padding: 8px 14px; }}
        QPushButton:hover {{ background: {c.accent_hover}; }}
        QPushButton:focus {{ border: 2px solid {c.warning}; }}
        QPushButton:disabled {{ background: {c.disabled}; border-color: {c.disabled}; color: {c.window_background}; }}
        QToolButton {{ background: {c.elevated_background}; color: {c.secondary_text}; border: 1px solid {c.border}; border-radius: 5px; padding: 3px; }}
        QToolButton:hover {{ background: {c.selection}; color: {c.primary_text}; }}
        QToolButton#overlayCollapseButton {{ background: rgba(37, 44, 51, 120); color: rgba(237, 242, 245, 150); border-color: rgba(59, 70, 80, 120); }}
        QToolButton#overlayCollapseButton:hover {{ background: rgba(69, 166, 213, 210); color: #ffffff; }}
        QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QDateTimeEdit, QSpinBox {{ background: {c.panel_background}; color: {c.primary_text}; border: 1px solid {c.border}; border-radius: 5px; padding: 6px; selection-background-color: {c.selection}; }}
        QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border: 2px solid {c.accent}; }}
        QTableView, QListView, QListWidget, QTreeView {{ background: {c.panel_background}; alternate-background-color: {c.elevated_background}; color: {c.primary_text}; border: 1px solid {c.border}; gridline-color: {c.border}; selection-background-color: {c.selection}; selection-color: {c.primary_text}; }}
        QHeaderView::section {{ background: {c.elevated_background}; color: {c.primary_text}; border: 0; border-right: 1px solid {c.border}; border-bottom: 1px solid {c.border}; padding: 7px; }}
        QTabWidget::pane {{ border: 1px solid {c.border}; background: {c.panel_background}; }}
        QTabBar::tab {{ background: {c.elevated_background}; color: {c.secondary_text}; padding: 8px 14px; border: 1px solid {c.border}; }}
        QTabBar::tab:selected {{ color: {c.primary_text}; border-bottom: 2px solid {c.accent}; }}
        QMenu, QToolTip {{ background: {c.elevated_background}; color: {c.primary_text}; border: 1px solid {c.border}; }}
        QMenu::item:selected {{ background: {c.selection}; }}
        QScrollBar:vertical {{ background: {c.window_background}; width: 12px; }}
        QScrollBar::handle:vertical {{ background: {c.border}; min-height: 24px; border-radius: 5px; }}
        QScrollBar:horizontal {{ background: {c.window_background}; height: 12px; }}
        QScrollBar::handle:horizontal {{ background: {c.border}; min-width: 24px; border-radius: 5px; }}
        QSlider::groove:horizontal {{ background: {c.border}; height: 5px; }}
        QSlider::handle:horizontal {{ background: {c.accent}; width: 14px; margin: -5px 0; border-radius: 7px; }}
        QSplitter::handle {{ background: {c.border}; }}
        QSplitter::handle:hover {{ background: {c.accent}; }}
        QLabel[role="secondary"] {{ color: {c.secondary_text}; }}
        QLabel[role="error"] {{ color: {c.error}; }}
        QLabel[role="warning"] {{ color: {c.warning}; }}
        """
