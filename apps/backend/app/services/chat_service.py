from app.db.models import Conversation, Message
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService
from app.services.ollama_service import OllamaService


class ChatService:

    def __init__(
        self,
        conversation_service: ConversationService,
        message_service: MessageService,
        ollama_service: OllamaService,
    ):
        self.conversation_service = conversation_service
        self.message_service = message_service
        self.ollama_service = ollama_service

    def create_chat(self, title: str) -> Conversation:
        return self.conversation_service.create_conversation(title)

    def add_user_message(
        self,
        conversation_id: str,
        content: str,
    ) -> Message:
        return self.message_service.create_message(
            conversation_id=conversation_id,
            role="user",
            content=content,
        )

    def get_history(
        self,
        conversation_id: str,
    ) -> list[Message]:
        return self.message_service.get_conversation_messages(
            conversation_id
        )

    def chat(
    self,
    message: str,
    conversation_id: str | None = None,
    ) -> dict:

        # 1. Create or get conversation
        if conversation_id is None:
            conversation = self.create_chat(
                title=message[:50]
            )
            conversation_id = conversation.id

        else:
            conversation = self.conversation_service.get_conversation(
                conversation_id
            )

            if conversation is None:
                raise ValueError(
                    f"Conversation '{conversation_id}' not found."
                )

        # 2. Save user message
        self.add_user_message(
            conversation_id=conversation_id,
            content=message,
        )

        # 3. Get conversation history
        history = self.get_history(
            conversation_id
        )

        # 4. Convert history to context
        context = "\n".join(
            f"{item.role}: {item.content}"
            for item in history
        )

        # 5. Ask Ollama
        response = self.ollama_service.chat(
            context
        )

        # 6. Save assistant response
        assistant_message = self.message_service.create_message(
            conversation_id=conversation_id,
            role="assistant",
            content=response["response"],
        )

        # 7. Return result
        return {
            "conversation_id": conversation_id,
            "message": assistant_message.content,
            "model": response["model"],
        }