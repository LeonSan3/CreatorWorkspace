import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from creator_workspace.services.app_setting_service import AppSettingService
from creator_workspace.ui.theme_manager import ThemeManager


def test_theme_modes_apply_and_persist(services):
    inbox, _jobs, _engine = services
    application = QApplication.instance() or QApplication([])
    settings = AppSettingService(inbox.session_factory)
    manager = ThemeManager(application, settings)
    for mode in ("light", "dark", "system"):
        manager.set_mode(mode)
        assert manager.mode == mode
        assert settings.get("appearance.theme") == mode
        assert application.styleSheet()
    manager.set_mode("dark")
    restored = ThemeManager(application, settings)
    assert restored.mode == "dark"
    restored.apply()
    assert application.palette().text().color() != application.palette().window().color()


def test_invalid_theme_mode_is_rejected(services):
    inbox, _jobs, _engine = services
    application = QApplication.instance() or QApplication([])
    manager = ThemeManager(application, AppSettingService(inbox.session_factory))
    try:
        manager.set_mode("neon")
    except ValueError:
        pass
    else:
        raise AssertionError("invalid theme mode must be rejected")

