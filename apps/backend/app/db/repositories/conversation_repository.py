from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.conversation import Conversation


class ConversationRepository:

    def __init__(self, session: Session):
        self.session = session

    def create(self, conversation: Conversation) -> Conversation:
        try:
            self.session.add(conversation)
            self.session.commit()
            self.session.refresh(conversation)

            return conversation

        except Exception:
            self.session.rollback()
            raise

    def get_by_id(self, conversation_id: str) -> Conversation | None:
        statement = select(Conversation).where(
            Conversation.id == conversation_id
        )

        return self.session.scalar(statement)

    def get_all(self) -> list[Conversation]:
        statement = select(Conversation)

        return list(self.session.scalars(statement).all())