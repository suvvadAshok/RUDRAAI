from app.db.models import Conversation
from app.db.repositories import ConversationRepository


class ConversationService:

    def __init__(
        self,
        repository: ConversationRepository,
    ):
        self.repository = repository

    def create_conversation(
        self,
        title: str,
    ) -> Conversation:

        conversation = Conversation(
            title=title,
        )

        return self.repository.create(conversation)

    def get_conversation(
        self,
        conversation_id: str,
    ) -> Conversation | None:

        return self.repository.get_by_id(
            conversation_id
        )

    def get_all_conversations(self) -> list[Conversation]:

        return self.repository.get_all()