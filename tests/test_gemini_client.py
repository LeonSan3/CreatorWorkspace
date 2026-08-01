from types import SimpleNamespace

from creator_workspace.integrations.gemini.client import GeminiClient
from creator_workspace.services.ai_call_log_service import AiCallLogService
from creator_workspace.services.secret_store import KeyringSecretStore


class MemorySecrets:
    persistent = True
    def __init__(self): self.values = {}
    def get(self, name): return self.values.get(name)
    def set(self, name, value): self.values[name] = value
    def delete(self, name): self.values.pop(name, None)


class FakeModels:
    def __init__(self): self.calls = 0
    def list(self):
        return [SimpleNamespace(name="models/gemini-test", display_name="Test", description="", supported_actions=["generateContent"])]
    def generate_content(self, **_kwargs):
        self.calls += 1
        return SimpleNamespace(text="安全摘要", parsed=None)


def test_gemini_secret_connection_models_and_private_call_log(services):
    inbox, _jobs, _engine = services
    secrets = MemorySecrets()
    fake = SimpleNamespace(models=FakeModels())
    client = GeminiClient(secrets, AiCallLogService(inbox.session_factory), lambda _key: fake)
    assert client.test_connection().error_code == "not_configured"
    secrets.set("gemini_api_key", "super-secret-key")
    assert client.test_connection().ok
    assert client.list_models()[0].name == "gemini-test"
    assert client.generate_text("gemini-test", "私人正文不能记录", task_type="summary") == "安全摘要"
    logs = AiCallLogService(inbox.session_factory).list_logs()
    assert logs[0].input_character_count == len("私人正文不能记录")
    assert "私人正文" not in (logs[0].error_message or "")
    with inbox.session_factory() as session:
        from sqlalchemy import text
        dump = " ".join(str(value) for row in session.execute(text("SELECT * FROM app_settings")) for value in row)
    assert "super-secret-key" not in dump
    secrets.delete("gemini_api_key")
    assert not client.configured


def test_gemini_retries_once_after_timeout():
    secrets = MemorySecrets(); secrets.set("gemini_api_key", "secret")
    models = FakeModels()
    def flaky(**_kwargs):
        models.calls += 1
        if models.calls == 1: raise TimeoutError("timeout")
        return SimpleNamespace(text="重试成功")
    models.generate_content = flaky
    client = GeminiClient(secrets, sdk_factory=lambda _key: SimpleNamespace(models=models))
    assert client.generate_text("model", "input", task_type="summary") == "重试成功"
    assert models.calls == 2


def test_keyring_value_is_cached_for_background_threads():
    class FakeKeyring:
        calls = 0
        def get_password(self, *_args):
            self.calls += 1
            return "cached-secret"
    store = KeyringSecretStore()
    store._persistent = True
    store._keyring = FakeKeyring()
    store._error = RuntimeError
    assert store.get("gemini_api_key") == "cached-secret"
    assert store.get("gemini_api_key") == "cached-secret"
    assert store._keyring.calls == 1


def test_secret_store_accepts_session_only_openai_key():
    store = KeyringSecretStore(initial_openai_key="openai-secret")
    assert store.get("openai_api_key") == "openai-secret"


def test_gemini_reuses_sdk_client_and_redacts_runtime_details():
    secrets = MemorySecrets(); secrets.set("gemini_api_key", "AIza" + "x" * 30)
    fake = SimpleNamespace(models=FakeModels())
    calls = []
    client = GeminiClient(secrets, sdk_factory=lambda _key: calls.append(1) or fake)
    client.list_models(); client.generate_text("gemini-test", "input", task_type="summary")
    assert len(calls) == 1
    error = client._map_error(RuntimeError("transport failed api_key=AIza" + "z" * 30))
    assert error.code == "sdk_runtime"
    assert "AIza" not in str(error)
    assert "[REDACTED]" in str(error) or "[API_KEY]" in str(error)
