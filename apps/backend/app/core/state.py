# app/core/state.py
from __future__ import annotations


class AppState:
    def __init__(self) -> None:
        self.active_model: str | None = None


state = AppState()
