import json
from pathlib import Path
from typing import Any

from app.core.logger import logger
from app.db.models.memory import Memory
from app.db.repositories.memory_repository import MemoryRepository
from app.db.session import SessionLocal
from app.schemas.memory import MemoryItem, UserProfileSummary
from app.services.ollama_service import ollama_service


class MemoryService:
    def __init__(self):
        self.chroma_client = None
        self.chroma_collection = None
        self._ollama_embed_available: bool | None = None
        self._init_chroma()

    def _init_chroma(self):
        """Initializes persistent local ChromaDB collection."""
        try:
            import chromadb
            from chromadb.config import Settings
            chroma_dir = Path("data/chroma")
            chroma_dir.mkdir(parents=True, exist_ok=True)
            self.chroma_client = chromadb.PersistentClient(path=str(chroma_dir.resolve()))
            self.chroma_collection = self.chroma_client.get_or_create_collection(
                name="rudra_memories",
                metadata={"description": "Long-term episodic and semantic memory for Rudra AI"},
            )
            logger.info("ChromaDB vector store initialized successfully.")
        except Exception as e:
            logger.warning(f"ChromaDB initialization deferred or unavailable: {e}")

    def _get_embedding(self, text: str) -> list[float] | None:
        """Uses Ollama nomic-embed-text only if installed; otherwise returns None immediately so ChromaDB uses its cached ONNX embedder."""
        if self._ollama_embed_available is False:
            return None
        if self._ollama_embed_available is None:
            try:
                models = ollama_service.list_models()
                installed = any("nomic-embed-text" in str(m.get("name", "")).lower() for m in models)
                self._ollama_embed_available = installed
                if not installed:
                    logger.info("nomic-embed-text not installed; using ChromaDB local ONNX embedder directly.")
                    return None
            except Exception:
                self._ollama_embed_available = False
                return None
        try:
            embed_resp = ollama_service.client.embeddings(
                model="nomic-embed-text",
                prompt=text,
            )
            return embed_resp.get("embedding")
        except Exception:
            self._ollama_embed_available = False
            return None

    def save_memory(self, category: str, key: str, value: str, confidence: float = 1.0) -> MemoryItem:
        with SessionLocal() as db:
            repo = MemoryRepository(db)
            mem = repo.save_or_update(category=category, key=key, value=value, confidence=confidence)
            item = MemoryItem(
                id=mem.id,
                category=mem.category,
                key=mem.key,
                value=mem.value,
                confidence=mem.confidence,
                created_at=mem.created_at.isoformat() if mem.created_at else None,
                updated_at=mem.updated_at.isoformat() if mem.updated_at else None,
            )

        # Also index in ChromaDB vector store if available
        if self.chroma_collection:
            try:
                document_text = f"[{category.upper()}] {key}: {value}"
                embedding = self._get_embedding(document_text)
                
                kwargs = {
                    "ids": [item.id],
                    "documents": [document_text],
                    "metadatas": [{"category": category, "key": key, "confidence": confidence}],
                }
                if embedding:
                    kwargs["embeddings"] = [embedding]

                self.chroma_collection.upsert(**kwargs)
            except Exception as e:
                logger.warning(f"Failed to upsert to ChromaDB: {e}")

        logger.info(f"Saved memory: [{category}] {key} = {value}")
        return item

    def search_memories(self, query: str, limit: int = 5) -> list[MemoryItem]:
        # 1. Try Vector Semantic Search in ChromaDB
        if self.chroma_collection:
            try:
                embedding = self._get_embedding(query)
                query_kwargs = {"n_results": limit}
                if embedding:
                    query_kwargs["query_embeddings"] = [embedding]
                else:
                    query_kwargs["query_texts"] = [query]

                results = self.chroma_collection.query(**query_kwargs)
                if results and results.get("ids") and results["ids"][0]:
                    found_ids = results["ids"][0]
                    with SessionLocal() as db:
                        repo = MemoryRepository(db)
                        items = []
                        for m_id in found_ids:
                            mem = repo.get_by_id(m_id)
                            if mem:
                                items.append(MemoryItem(
                                    id=mem.id,
                                    category=mem.category,
                                    key=mem.key,
                                    value=mem.value,
                                    confidence=mem.confidence,
                                    created_at=mem.created_at.isoformat() if mem.created_at else None,
                                    updated_at=mem.updated_at.isoformat() if mem.updated_at else None,
                                ))
                        if items:
                            return items
            except Exception as e:
                logger.warning(f"ChromaDB search fallback to SQLite: {e}")

        # 2. Fallback to SQLite text search
        with SessionLocal() as db:
            repo = MemoryRepository(db)
            mems = repo.search(query)[:limit]
            return [
                MemoryItem(
                    id=m.id,
                    category=m.category,
                    key=m.key,
                    value=m.value,
                    confidence=m.confidence,
                    created_at=m.created_at.isoformat() if m.created_at else None,
                    updated_at=m.updated_at.isoformat() if m.updated_at else None,
                )
                for m in mems
            ]

    def get_all_memories(self) -> list[MemoryItem]:
        with SessionLocal() as db:
            repo = MemoryRepository(db)
            return [
                MemoryItem(
                    id=m.id,
                    category=m.category,
                    key=m.key,
                    value=m.value,
                    confidence=m.confidence,
                    created_at=m.created_at.isoformat() if m.created_at else None,
                    updated_at=m.updated_at.isoformat() if m.updated_at else None,
                )
                for m in repo.get_all()
            ]

    def delete_memory(self, memory_id: str) -> bool:
        with SessionLocal() as db:
            repo = MemoryRepository(db)
            success = repo.delete(memory_id)

        if success and self.chroma_collection:
            try:
                self.chroma_collection.delete(ids=[memory_id])
            except Exception:
                pass
        return success

    def get_profile_summary(self) -> UserProfileSummary:
        all_memories = self.get_all_memories()
        
        profile = [m for m in all_memories if m.category in ("profile", "fact")]
        preferences = [m for m in all_memories if m.category == "preference"]
        habits = [m for m in all_memories if m.category in ("habit", "goal")]

        return UserProfileSummary(
            total_memories=len(all_memories),
            profile_facts=profile,
            preferences=preferences,
            habits_and_goals=habits,
        )

    def get_context_injection_string(self) -> str:
        """Constructs a concise memory prompt block to inject into the LLM system prompt."""
        summary = self.get_profile_summary()
        if summary.total_memories == 0:
            return ""

        lines = ["\n--- User Profile & Long-Term Memories ---"]
        for p in summary.profile_facts[:8]:
            lines.append(f"• {p.key}: {p.value}")
        for pref in summary.preferences[:8]:
            lines.append(f"• Preference ({pref.key}): {pref.value}")
        for h in summary.habits_and_goals[:6]:
            lines.append(f"• Habit/Goal ({h.key}): {h.value}")
        lines.append("------------------------------------------\n")

        return "\n".join(lines)


memory_service = MemoryService()
