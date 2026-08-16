from app.db.models import Conversation, Message
from app.services.conversation_service import ConversationService
from app.services.message_service import MessageService


class ChatService:

    def __init__(
        self,
        conversation_service: ConversationService,
        message_service: MessageService,
    ):
        self.conversation_service = conversation_service
        self.message_service = message_service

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