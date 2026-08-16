from app.db.repositories import ConversationRepository
from app.db.session import SessionLocal
from app.services.conversation_service import ConversationService


session = SessionLocal()

repository = ConversationRepository(session)
service = ConversationService(repository)


# Create
conversation = service.create_conversation(
    "Learning Python Backend"
)

print("Created:")
print("ID:", conversation.id)
print("Title:", conversation.title)


# Get one
found = service.get_conversation(
    conversation.id
)

print("\nFetched:")
print("ID:", found.id)
print("Title:", found.title)


# Get all
conversations = service.get_all_conversations()

print("\nAll conversations:")

for conversation in conversations:
    print(
        conversation.id,
        "|",
        conversation.title,
    )


session.close()