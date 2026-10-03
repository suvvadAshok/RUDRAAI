from app.services.ollama_service import OllamaService
from app.services.vision_service import VisionService


ollama_service = OllamaService()

vision_service = VisionService(
    ollama_service=ollama_service
)

response = vision_service.analyze_image(
    image_path=r"C:\Users\suvva\OneDrive\Desktop\test.png",
    prompt="What is shown in this image?",
)

print("\nRudra Vision Response:")
print(response)