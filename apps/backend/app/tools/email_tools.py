from app.services.gmail_service import gmail_service
from app.tools.registry import tool_registry


@tool_registry.register(
    name="check_unread_emails",
    description="Checks the user's Gmail inbox for unread emails and returns sender, subject, date, and preview snippet.",
)
def check_unread_emails(max_count: int = 5) -> dict:
    if not gmail_service.is_configured():
        return {
            "status": "not_configured",
            "message": "Gmail is not configured. Please add GMAIL_EMAIL and GMAIL_APP_PASSWORD to your .env file.",
            "unread_count": 0,
            "emails": [],
        }

    emails = gmail_service.fetch_unread_emails(max_count=max_count)
    return {
        "status": "success",
        "unread_count": len(emails),
        "emails": [
            {
                "id": em.id,
                "sender": em.sender,
                "subject": em.subject,
                "date": em.date,
                "snippet": em.snippet,
            }
            for em in emails
        ],
    }


@tool_registry.register(
    name="get_inbox_summary",
    description="Produces an executive summary and analysis of unread emails in the user's Gmail inbox.",
)
def get_inbox_summary(max_count: int = 5) -> dict:
    summary = gmail_service.summarize_inbox(max_count=max_count)
    return {
        "status": summary.status,
        "configured": summary.configured,
        "unread_count": summary.unread_count,
        "executive_summary": summary.executive_summary,
        "spoken_summary": summary.spoken_summary,
    }
