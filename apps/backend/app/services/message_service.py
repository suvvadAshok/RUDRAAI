from app.db.models import Message
from app.db.repositories import MessageRepository


class MessageService:
    def __init__(
        self,
        repository: MessageRepository,
    ):
        self.repository = repository

    def create_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
    ) -> Message:

        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=content,
        )

        return self.repository.create(message)

    def get_message(
        self,
        message_id: str,
    ) -> Message | None:

        return self.repository.get_by_id(message_id)

    def get_conversation_messages(
        self,
        conversation_id: str,
    ) -> list[Message]:

        return self.repository.get_by_conversation_id(conversation_id)
