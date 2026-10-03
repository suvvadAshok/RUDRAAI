from sqlalchemy.orm import Session
from app.db.models.memory import Memory


class MemoryRepository:
    def __init__(self, db: Session):
        self.db = db

    def save_or_update(self, category: str, key: str, value: str, confidence: float = 1.0) -> Memory:
        memory = self.db.query(Memory).filter(Memory.key == key.strip().lower()).first()
        if memory:
            memory.category = category.strip().lower()
            memory.value = value.strip()
            memory.confidence = confidence
        else:
            memory = Memory(
                category=category.strip().lower(),
                key=key.strip().lower(),
                value=value.strip(),
                confidence=confidence,
            )
            self.db.add(memory)
        self.db.commit()
        self.db.refresh(memory)
        return memory

    def get_by_id(self, memory_id: str) -> Memory | None:
        return self.db.query(Memory).filter(Memory.id == memory_id).first()

    def get_by_key(self, key: str) -> Memory | None:
        return self.db.query(Memory).filter(Memory.key == key.strip().lower()).first()

    def get_by_category(self, category: str) -> list[Memory]:
        return self.db.query(Memory).filter(Memory.category == category.strip().lower()).all()

    def get_all(self) -> list[Memory]:
        return self.db.query(Memory).order_by(Memory.created_at.desc()).all()

    def search(self, query: str) -> list[Memory]:
        q = f"%{query.strip().lower()}%"
        return self.db.query(Memory).filter(
            (Memory.key.ilike(q)) | (Memory.value.ilike(q)) | (Memory.category.ilike(q))
        ).all()

    def delete(self, memory_id: str) -> bool:
        memory = self.get_by_id(memory_id)
        if memory:
            self.db.delete(memory)
            self.db.commit()
            return True
        return False
