class OllamaConnectionError(Exception):
    """Raised when Ollama server cannot be reached."""

    def __init__(self, message: str = "Unable to connect to Ollama"):
        self.message = message
        super().__init__(self.message)


class NoModelsFoundError(Exception):
    """Raised when no Ollama models are installed."""

    def __init__(self, message: str = "No Ollama models found"):
        self.message = message
        super().__init__(self.message)