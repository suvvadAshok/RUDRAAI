"""Shared API/Task contract documentation & schema version marker (Blueprint Section 3.1)."""

CONTRACT_VERSION = "2.0.0"

TASK_LIFECYCLE_STATES = (
    "created",
    "planning",
    "awaiting_approval",
    "running",
    "verifying",
    "completed",
    "failed",
    "cancelled",
)

RISK_TIERS = ("R0", "R1", "R2", "R3")
COMPUTER_USE_MODES = ("guide", "dry_run", "drive", "background")
