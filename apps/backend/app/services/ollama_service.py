import ollama

from app.core.config import settings
from app.core.logger import logger
from app.core.state import state
from app.exceptions.custom_exceptions import (
    NoModelsFoundError,
    OllamaConnectionError,
)


class OllamaService:
    def __init__(self):
        self.client = ollama.Client(host=settings.OLLAMA_HOST)
        self.vision_model = settings.OLLAMA_VISION_MODEL

    def is_connected(self) -> bool:
        try:
            self.client.list()
            return True
        except Exception:
            logger.warning("Unable to connect to Ollama.")
            return False

    def list_models(self) -> list[dict]:
        logger.info("Fetching available models.")

        try:
            response = self.client.list()
        except Exception as e:
            logger.exception("Failed to fetch models from Ollama.")
            raise OllamaConnectionError() from e

        if not response.models:
            logger.warning("No Ollama models found.")
            raise NoModelsFoundError()

        return [
            {
                "name": model.model,
                "size": model.size,
            }
            for model in response.models
        ]

    def get_active_model(self) -> str:
        if state.active_model:
            logger.debug(
                "Using active model '%s'.",
                state.active_model,
            )
            return state.active_model

        models = self.list_models()

        state.active_model = models[0]["name"]

        logger.info(
            "Selected default model '%s'.",
            state.active_model,
        )

        return state.active_model

    def chat(self, messages: list[dict[str, str]]) -> dict:
        model = self.get_active_model()

        try:
            response = self.client.chat(
                model=model,
                messages=messages,
            )

            return {
                "model": response["model"],
                "response": response["message"]["content"],
            }

        except Exception as e:
            logger.exception(
                "Failed to generate response from Ollama."
            )
            raise OllamaConnectionError() from e
        
    def set_active_model(self, model_name: str) -> str:
        models = self.list_models()

        if not any(model["name"] == model_name for model in models):
            raise NoModelsFoundError(
                f"Model '{model_name}' is not installed."
            )

        state.active_model = model_name

        logger.info(
            "Active model changed to '%s'.",
            model_name,
        )

        return state.active_model

    def chat_with_image(
    self,
    messages: list[dict],
    ) -> dict:

        try:
            response = self.client.chat(
                model=self.vision_model,
                messages=messages,
            )

            return {
                "model": response["model"],
                "response": response["message"]["content"],
            }

        except Exception as e:
            logger.exception(
                "Failed to generate vision response from Ollama."
            )
            raise OllamaConnectionError() from e

        
ollama_service = OllamaService()