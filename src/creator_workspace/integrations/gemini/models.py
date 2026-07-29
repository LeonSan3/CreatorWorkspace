from dataclasses import dataclass


@dataclass(frozen=True)
class GeminiModelInfo:
    name: str
    display_name: str
    description: str = ""
    supports_generate_content: bool = True


@dataclass(frozen=True)
class ConnectionTestResult:
    ok: bool
    message: str
    model_count: int = 0
    error_code: str | None = None
