from __future__ import annotations

from sqlalchemy.orm import Session, sessionmaker

from creator_workspace.db.models import AppSetting
from creator_workspace.db.session import session_scope


class AppSettingService:
    def __init__(self, session_factory: sessionmaker[Session]):
        self.session_factory = session_factory

    def get(self, key: str, default: str | None = None) -> str | None:
        with session_scope(self.session_factory) as session:
            setting = session.get(AppSetting, key)
            return setting.value if setting and setting.value is not None else default

    def set(self, key: str, value: str) -> None:
        with session_scope(self.session_factory) as session:
            setting = session.get(AppSetting, key)
            if setting is None:
                session.add(AppSetting(key=key, value=value))
            else:
                setting.value = value

    def delete(self, key: str) -> None:
        with session_scope(self.session_factory) as session:
            setting = session.get(AppSetting, key)
            if setting is not None:
                session.delete(setting)
