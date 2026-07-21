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

    def chat(self, message: str) -> dict:
        model_name = self.get_active_model()

        logger.info(
            "Generating response using model '%s'.",
            model_name,
        )

        try:
            response = self.client.chat(
                model=model_name,
                messages=[
                    {
                        "role": "user",
                        "content": message,
                    }
                ],
            )
        except Exception as e:
            logger.exception(
                "Failed to generate chat response using model '%s'.",
                model_name,
            )
            raise OllamaConnectionError() from e

        logger.info("Response generated successfully.")

        return {
            "model": response["model"],
            "response": response["message"]["content"],
        }
    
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


ollama_service = OllamaService()