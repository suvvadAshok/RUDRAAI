from pathlib import Path

from app.services.ollama_service import OllamaService


class VisionService:

    def __init__(self, ollama_service: OllamaService):
        self.ollama_service = ollama_service

    def analyze_image(
    self,
    image_path: str,
    prompt: str,
    messages: list[dict] | None = None,
    ) -> str:

        path = Path(image_path)

        if not path.exists():
            raise FileNotFoundError(
                f"Image file not found: {image_path}"
            )

        if not path.is_file():
            raise ValueError(
                f"Image path is not a file: {image_path}"
            )

        if not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        if messages is None:
            messages = [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [image_path],
                }
            ]

        response = self.ollama_service.chat_with_image(
            messages=messages,
        )


        return response["response"]