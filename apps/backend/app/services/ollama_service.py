import ollama

from app.core.config import settings


class OllamaService:
    def __init__(self):
        self.client = ollama.Client(host=settings.OLLAMA_HOST)

    def list_models(self):
        return self.client.list()


ollama_service = OllamaService()