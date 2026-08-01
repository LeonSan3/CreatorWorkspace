from __future__ import annotations

from typing import Protocol


class SecretStore(Protocol):
    def get(self, name: str) -> str | None: ...
    def set(self, name: str, value: str) -> None: ...
    def delete(self, name: str) -> None: ...
    @property
    def persistent(self) -> bool: ...


class KeyringSecretStore:
    SERVICE = "CreatorWorkspace"

    def __init__(self, initial_session_key: str | None = None, initial_openai_key: str | None = None):
        self._session: dict[str, str] = {}
        if initial_session_key:
            self._session["gemini_api_key"] = initial_session_key
        if initial_openai_key:
            self._session["openai_api_key"] = initial_openai_key
        try:
            import keyring
            from keyring.errors import KeyringError
            self._keyring, self._error = keyring, KeyringError
            backend = keyring.get_keyring()
            self._persistent = getattr(backend, "priority", 0) > 0
        except Exception:
            self._keyring = None
            self._error = Exception
            self._persistent = False

    @property
    def persistent(self) -> bool:
        return self._persistent

    def get(self, name: str) -> str | None:
        if name in self._session:
            return self._session[name]
        if self._persistent:
            try:
                value = self._keyring.get_password(self.SERVICE, name)
                if value:
                    self._session[name] = value
                return value
            except self._error:
                self._persistent = False
        return self._session.get(name)

    def set(self, name: str, value: str) -> None:
        if not value:
            raise ValueError("API Key 不能为空")
        if self._persistent:
            try:
                self._keyring.set_password(self.SERVICE, name, value)
                self._session[name] = value
                return
            except self._error as exc:
                self._persistent = False
                raise RuntimeError("Windows 凭据管理器不可用；Key 未保存。可选择仅本次会话使用。") from exc
        self._session[name] = value

    def delete(self, name: str) -> None:
        self._session.pop(name, None)
        if self._persistent:
            try:
                self._keyring.delete_password(self.SERVICE, name)
            except self._error:
                pass
