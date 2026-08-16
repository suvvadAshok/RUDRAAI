from app.db.session import SessionLocal
from app.db.models.conversation import Conversation
from app.db.models.message import Message
from sqlalchemy import select


session = SessionLocal()

# Get an existing conversation
conversation = session.query(Conversation).first()

if conversation is None:
    print("No conversation found.")
    session.close()
    exit()

# Create a message belonging to that conversation
message = Message(
    conversation_id=conversation.id,
    role="user",
    content="Hello Rudra, this is my first saved message!",
)

session.add(message)
session.commit()

print("Message created!")
print("Message ID:", message.id)
print("Conversation ID:", message.conversation_id)
print("Role:", message.role)
print("Content:", message.content)

statement = select(Message).where(
    Message.conversation_id == conversation.id
)

messages = session.scalars(statement).all()

print("\nMessages in conversation:")

for message in messages:
    print(
        message.role,
        "|",
        message.content,
    )

session.close()