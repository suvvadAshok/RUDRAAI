from datetime import datetime
from pydantic import BaseModel, Field


class MemoryCreateRequest(BaseModel):
    category: str = Field("fact", description="Category: 'profile', 'preference', 'fact', 'habit', 'goal'.")
    key: str = Field(..., description="Unique key or topic for this memory.")
    value: str = Field(..., description="Details/content of the memory.")
    confidence: float = Field(1.0, description="Confidence score between 0.0 and 1.0.")


class MemoryItem(BaseModel):
    id: str
    category: str
    key: str
    value: str
    confidence: float
    created_at: str | None = None
    updated_at: str | None = None


class MemorySearchRequest(BaseModel):
    query: str = Field(..., description="Search query or keyword.")
    limit: int = Field(5, description="Maximum number of memories to return.")


class UserProfileSummary(BaseModel):
    total_memories: int
    profile_facts: list[MemoryItem]
    preferences: list[MemoryItem]
    habits_and_goals: list[MemoryItem]
