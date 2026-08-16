from app.db.models import Message
from app.db.repositories import MessageRepository
from app.db.session import SessionLocal


session = SessionLocal()

repository = MessageRepository(session)


# Create
message = Message(
    conversation_id="02667ac3-1eea-4b01-8b6e-3f29c403e0da",
    role="user",
    content="Testing MessageRepository",
)

created = repository.create(message)

print("Created message:")
print("ID:", created.id)
print("Content:", created.content)


# Get by ID
found = repository.get_by_id(created.id)

print("\nFound message:")
print("ID:", found.id)
print("Content:", found.content)


# Get conversation messages
messages = repository.get_by_conversation_id(
    created.conversation_id
)

print("\nConversation messages:")

for message in messages:
    print(
        message.created_at,
        "|",
        message.role,
        "|",
        message.content,
    )


session.close()