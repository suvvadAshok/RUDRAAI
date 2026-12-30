import os
import threading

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
        self.client = ollama.Client(host=settings.OLLAMA_HOST, timeout=settings.OLLAMA_TIMEOUT_SECONDS)
        self._warmup_started = False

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
        """Returns the primary text & reasoning model that supports tool calling."""
        if state.active_model:
            return state.active_model

        models = self.list_models()
        model_names = [m["name"] for m in models]

        # 1. Prefer explicit text model from config
        if settings.OLLAMA_TEXT_MODEL in model_names:
            state.active_model = settings.OLLAMA_TEXT_MODEL
            logger.info(f"Selected configured text model '{state.active_model}'.")
            return state.active_model

        # 2. Prefer non-vision models for reasoning & tools (exclude 'vl', 'vision', 'llava')
        text_models = [name for name in model_names if not any(tag in name.lower() for tag in ["vl", "vision", "llava", "moondream"])]
        if text_models:
            selected = str(text_models[0])
            state.active_model = selected
            logger.info(f"Selected text reasoning model '{selected}'.")
            return selected

        fallback = str(model_names[0])
        state.active_model = fallback
        return fallback

    def get_vision_model(self) -> str:
        """Returns the vision model for image/screen analysis."""
        models = self.list_models()
        model_names = [m["name"] for m in models]

        # 1. Prefer configured vision model
        if settings.OLLAMA_VISION_MODEL in model_names:
            return settings.OLLAMA_VISION_MODEL

        # 2. Look for models with 'vl', 'vision', 'llava', 'moondream'
        vision_models = [name for name in model_names if any(tag in name.lower() for tag in ["vl", "vision", "llava", "moondream"])]
        if vision_models:
            return vision_models[0]

        return self.get_active_model()

    def unload_model(self, model_name: str) -> None:
        """Immediately unloads a model from RAM/VRAM by setting keep_alive=0."""
        try:
            self.client.generate(model=model_name, prompt="", keep_alive=0)
            logger.info(f"Unloaded model '{model_name}' from RAM/VRAM.")
        except Exception as e:
            logger.debug(f"Model unload skipped for '{model_name}': {e}")

    def warmup_active_model_async(self) -> None:
        """Pre-loads the active local text model in a background thread so first chat replies are fast."""
        if self._warmup_started or os.environ.get("PYTEST_CURRENT_TEST"):
            return
        self._warmup_started = True

        def _warm() -> None:
            try:
                if not self.is_connected():
                    return
                model = self.get_active_model()
                logger.info(
                    f"Pre-warming local Ollama text model '{model}' in background (keep_alive={settings.OLLAMA_TEXT_KEEP_ALIVE})."
                )
                self.client.chat(
                    model=model,
                    messages=[{"role": "user", "content": "ok"}],
                    options={"num_ctx": settings.OLLAMA_NUM_CTX, "num_predict": 1},
                    keep_alive=settings.OLLAMA_TEXT_KEEP_ALIVE,
                    **self.extra_chat_kwargs(model),
                )
                logger.info(f"Local Ollama text model '{model}' is warm and ready.")
            except Exception as exc:
                logger.debug(f"Background Ollama warmup skipped: {exc}")

        threading.Thread(target=_warm, name="ollama-warmup", daemon=True).start()

    @staticmethod
    def extra_chat_kwargs(model_name: str) -> dict:
        """Disables slow hidden thinking tokens on Qwen3 models by default for fast interactive replies."""
        if "qwen3" in (model_name or "").lower() and os.environ.get("OLLAMA_THINK_MODE", "").strip().lower() != "true":
            return {"think": False}
        return {}

    def chat(self, messages: list[dict[str, str]], num_predict: int = 512) -> dict:
        model = self.get_active_model()

        try:
            response = self.client.chat(
                model=model,
                messages=messages,
                options={
                    "num_ctx": settings.OLLAMA_NUM_CTX,
                    "num_predict": num_predict,
                    "num_thread": int(settings.OLLAMA_NUM_THREAD),
                },
                keep_alive=settings.OLLAMA_TEXT_KEEP_ALIVE,
                **self.extra_chat_kwargs(model),
            )

            return {
                "model": response["model"],
                "response": response["message"]["content"],
            }

        except Exception as e:
            logger.exception("Failed to generate response from Ollama.")
            raise OllamaConnectionError() from e

    def set_active_model(self, model_name: str) -> str:
        models = self.list_models()

        if not any(model["name"] == model_name for model in models):
            raise NoModelsFoundError(f"Model '{model_name}' is not installed.")

        state.active_model = model_name
        logger.info(f"Active model changed to '{model_name}'.")
        return state.active_model

    def chat_with_image(
        self,
        messages: list[dict],
        image_path: str | None = None,
        image_paths: list[str] | None = None,
        num_predict: int = 650,
    ) -> dict:
        vision_model = self.get_vision_model()
        text_model = self.get_active_model()

        # On 8GB RAM laptops, unload the text model before loading the 3.2GB vision model so both never sit in RAM together
        if vision_model != text_model:
            self.unload_model(text_model)

        all_paths: list[str] = []
        if image_path:
            all_paths.append(image_path)
        if image_paths:
            for p in image_paths:
                if p and p not in all_paths:
                    all_paths.append(p)

        vision_ctx = max(int(settings.OLLAMA_NUM_CTX), int(settings.OLLAMA_VISION_NUM_CTX))
        vision_timeout = max(float(settings.OLLAMA_TIMEOUT_SECONDS), float(settings.OLLAMA_VISION_TIMEOUT_SECONDS))
        logger.info(
            f"Analyzing {max(1, len(all_paths))} image(s) with vision model '{vision_model}' "
            f"(num_ctx={vision_ctx}, keep_alive={settings.OLLAMA_VISION_KEEP_ALIVE}, timeout={vision_timeout}s)."
        )

        # Format messages for vision model
        formatted_messages = []
        for msg in messages:
            item = {
                "role": msg.get("role", "user"),
                "content": msg.get("content", ""),
            }
            if "images" in msg:
                item["images"] = list(msg["images"])
            formatted_messages.append(item)

        # Attach image(s) to latest user message if provided
        if all_paths and formatted_messages:
            if "images" not in formatted_messages[-1]:
                formatted_messages[-1]["images"] = []
            for p in all_paths:
                if p not in formatted_messages[-1]["images"]:
                    formatted_messages[-1]["images"].append(p)

        try:
            vision_client = ollama.Client(host=settings.OLLAMA_HOST, timeout=vision_timeout)
            response = vision_client.chat(
                model=vision_model,
                messages=formatted_messages,
                options={
                    "num_ctx": vision_ctx,
                    "num_predict": num_predict,
                    "num_thread": int(settings.OLLAMA_NUM_THREAD),
                },
                keep_alive=settings.OLLAMA_VISION_KEEP_ALIVE,
            )

            return {
                "model": response["model"],
                "response": response["message"]["content"],
            }

        except Exception as e:
            logger.exception("Failed to generate vision response from Ollama.")
            raise OllamaConnectionError(str(e)) from e


ollama_service = OllamaService()
