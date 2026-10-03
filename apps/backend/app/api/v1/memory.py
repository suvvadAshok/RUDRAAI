from fastapi import APIRouter, HTTPException
from app.schemas.memory import (
    MemoryCreateRequest,
    MemoryItem,
    MemorySearchRequest,
    UserProfileSummary,
)
from app.services.memory_service import memory_service

router = APIRouter(prefix="/memory", tags=["Long-Term Memory"])


@router.get("/", response_model=list[MemoryItem])
def get_all_memories():
    """
    Returns all long-term user memories.
    """
    return memory_service.get_all_memories()


@router.post("/", response_model=MemoryItem)
def create_memory(request: MemoryCreateRequest):
    """
    Saves a new user fact, habit, goal, or preference into long-term memory.
    """
    return memory_service.save_memory(
        category=request.category,
        key=request.key,
        value=request.value,
        confidence=request.confidence,
    )


@router.post("/search", response_model=list[MemoryItem])
def search_memories(request: MemorySearchRequest):
    """
    Searches memories using ChromaDB vector semantic search and text matching.
    """
    return memory_service.search_memories(query=request.query, limit=request.limit)


@router.get("/profile", response_model=UserProfileSummary)
def get_user_profile():
    """
    Returns the organized user profile summary categorized by facts, preferences, habits, and goals.
    """
    return memory_service.get_profile_summary()


@router.delete("/{memory_id}")
def delete_memory(memory_id: str):
    """
    Deletes a memory item by ID from SQLite and ChromaDB.
    """
    success = memory_service.delete_memory(memory_id)
    if not success:
        raise HTTPException(status_code=404, detail="Memory item not found.")
    return {"status": "success", "deleted_id": memory_id}
