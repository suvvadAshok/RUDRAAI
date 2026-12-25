"""RUDRA internal and external service adapters (Sprint 4+)."""
from app.adapters.vidora_adapter import register_vidora_capabilities, vidora_adapter

__all__ = ["register_vidora_capabilities", "vidora_adapter"]
