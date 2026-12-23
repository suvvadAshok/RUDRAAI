"""Typed, feature-flagged Computer-Use tools registered into central ToolRegistry (Phase 4 / Ticket 16)."""
from __future__ import annotations

from app.computer_use.controller import computer_use_controller
from app.tools.registry import tool_registry


@tool_registry.register(
    name="observe_desktop_state",
    description="Captures an on-demand, privacy-redacted desktop observation (active window and accessible UI elements).",
)
def observe_desktop_state() -> dict:
    return computer_use_controller.observe_desktop()


@tool_registry.register(
    name="open_approved_project",
    description="Opens and verifies an explicitly approved project workspace on the Windows laptop.",
)
def open_approved_project(project_name: str = "rudra", launch_editor: bool = False) -> dict:
    return computer_use_controller.open_approved_project(
        project_name=project_name,
        launch_editor=launch_editor,
    )


@tool_registry.register(
    name="verify_project_health",
    description="Runs a predefined localhost-only HTTP health check for an approved project and returns verified status.",
)
def verify_project_health(project_name: str = "rudra", health_url: str = "") -> dict:
    return computer_use_controller.verify_project_health(
        project_name=project_name,
        health_url=health_url,
    )


@tool_registry.register(
    name="computer_use_click_target",
    description="Clicks a freshly observed, accessibility-verified (or coordinate-validated) desktop UI target.",
)
def computer_use_click_target(
    observation_id: str,
    element_name: str = "",
    element_role: str = "",
    fallback_x: int | None = None,
    fallback_y: int | None = None,
    dry_run: bool = True,
) -> dict:
    return computer_use_controller.click_verified_target(
        observation_id=observation_id,
        element_name=element_name,
        element_role=element_role,
        fallback_x=fallback_x,
        fallback_y=fallback_y,
        dry_run=dry_run,
    )


@tool_registry.register(
    name="computer_use_type_text",
    description="Types bounded text into a freshly observed, accessibility-verified non-sensitive desktop target.",
)
def computer_use_type_text(
    observation_id: str,
    text: str,
    element_name: str = "",
    element_role: str = "",
    dry_run: bool = True,
) -> dict:
    return computer_use_controller.type_into_verified_target(
        observation_id=observation_id,
        text=text,
        element_name=element_name,
        element_role=element_role,
        dry_run=dry_run,
    )


@tool_registry.register(
    name="computer_use_scroll",
    description="Scrolls up or down in a freshly observed non-sensitive active desktop view.",
)
def computer_use_scroll(
    observation_id: str,
    direction: str = "down",
    amount: int = 3,
    dry_run: bool = True,
) -> dict:
    return computer_use_controller.scroll_active_view(
        observation_id=observation_id,
        direction=direction,
        amount=amount,
        dry_run=dry_run,
    )
