from app.db.session import SessionLocal

from app.db.repositories.conversation_repository import ConversationRepository
from app.db.repositories.message_repository import MessageRepository

from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.services.ollama_service import OllamaService
from app.services.vision_service import VisionService
from app.services.chat_service import ChatService


session = SessionLocal()

conversation_repository = ConversationRepository(session)
message_repository = MessageRepository(session)

conversation_service = ConversationService(
    conversation_repository
)

message_service = MessageService(
    message_repository
)

ollama_service = OllamaService()

vision_service = VisionService(
    ollama_service
)

chat_service = ChatService(
    conversation_service=conversation_service,
    message_service=message_service,
    ollama_service=ollama_service,
    vision_service=vision_service,
)


response = chat_service.chat_with_image(
    image_path=r"C:\Users\suvva\OneDrive\Desktop\test.png",
    prompt="What do you see in this image?",
)

print("\nRudra Vision Chat Response:")
print(response)

session.close()