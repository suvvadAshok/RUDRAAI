from sqlalchemy import select

from app.db.models import Conversation
from app.db.repositories import MessageRepository
from app.db.session import SessionLocal
from app.services.message_service import MessageService


session = SessionLocal()

message_repository = MessageRepository(session)
message_service = MessageService(message_repository)


# Get an existing conversation
conversation = session.scalar(
    select(Conversation).limit(1)
)

if conversation is None:
    print("No conversation found.")
    session.close()
    exit()


# Create message
message = message_service.create_message(
    conversation_id=conversation.id,
    role="user",
    content="Testing MessageService",
)

print("Created message:")
print("ID:", message.id)
print("Conversation ID:", message.conversation_id)
print("Role:", message.role)
print("Content:", message.content)


# Get message
found_message = message_service.get_message(
    message.id
)

print("\nFetched message:")
print("ID:", found_message.id)
print("Content:", found_message.content)


# Get conversation history
messages = message_service.get_conversation_messages(
    conversation.id
)

print("\nConversation history:")

for item in messages:
    print(
        item.role,
        "|",
        item.content,
    )


session.close()