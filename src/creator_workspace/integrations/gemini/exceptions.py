class GeminiClientError(RuntimeError):
    def __init__(self, message: str, code: str = "unknown"):
        super().__init__(message)
        self.code = code


class GeminiNotConfiguredError(GeminiClientError):
    def __init__(self):
        super().__init__("尚未配置 Gemini API，请前往 Settings → AI / Gemini。", "not_configured")
