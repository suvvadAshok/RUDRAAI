"""RUDRA internal and Phase 7 external service adapters."""
from app.adapters.calendar_adapter import calendar_adapter, register_calendar_capabilities
from app.adapters.github_adapter import github_adapter, register_github_capabilities
from app.adapters.gmail_adapter import gmail_adapter, register_gmail_capabilities
from app.adapters.job_search_adapter import job_search_adapter, register_job_search_capabilities
from app.adapters.oauth_service import oauth_pkce_service
from app.adapters.social_adapters import register_social_capabilities, social_adapter
from app.adapters.vercel_adapter import register_vercel_capabilities, vercel_adapter
from app.adapters.vidora_adapter import register_vidora_capabilities, vidora_adapter
from app.adapters.whatsapp_adapter import register_whatsapp_capabilities, whatsapp_adapter


def register_all_phase7_connectors(*, caller_id: str = "system") -> int:
    """Idempotently registers Vidora + all official connectors into CapabilityCatalog & ExecutionBroker."""
    total = 0
    for fn in (
        register_vidora_capabilities,
        register_github_capabilities,
        register_vercel_capabilities,
        register_gmail_capabilities,
        register_calendar_capabilities,
        register_social_capabilities,
        register_whatsapp_capabilities,
        register_job_search_capabilities,
    ):
        total += len(fn(caller_id=caller_id))
    return total


__all__ = [
    "calendar_adapter",
    "github_adapter",
    "gmail_adapter",
    "job_search_adapter",
    "oauth_pkce_service",
    "register_all_phase7_connectors",
    "register_calendar_capabilities",
    "register_github_capabilities",
    "register_gmail_capabilities",
    "register_job_search_capabilities",
    "register_social_capabilities",
    "register_vercel_capabilities",
    "register_vidora_capabilities",
    "register_whatsapp_capabilities",
    "social_adapter",
    "vercel_adapter",
    "vidora_adapter",
    "whatsapp_adapter",
]
