from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.message import Message


class MessageRepository:

    def __init__(self, session: Session):
        self.session = session

    def create(self, message: Message) -> Message:
        try:
            self.session.add(message)
            self.session.commit()
            self.session.refresh(message)

            return message

        except Exception:
            self.session.rollback()
            raise

    def get_by_id(self, message_id: str) -> Message | None:
        statement = select(Message).where(
            Message.id == message_id
        )

        return self.session.scalar(statement)

    def get_by_conversation_id(
        self,
        conversation_id: str,
    ) -> list[Message]:

        statement = (
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
        )

        return list(self.session.scalars(statement).all())