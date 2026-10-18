from fastapi import APIRouter, Query
from app.schemas.email import EmailInboxStatus, EmailItem, EmailSummaryResponse
from app.services.gmail_service import gmail_service

router = APIRouter(prefix="/email", tags=["Gmail Inbox"])


@router.get("/status", response_model=EmailInboxStatus)
def get_email_status():
    """
    Checks whether Gmail IMAP is configured and tests current connection.
    """
    return gmail_service.get_inbox_status()


@router.get("/unread", response_model=list[EmailItem])
def get_unread_emails(
    max_count: int = Query(5, ge=1, le=20, description="Max number of unread emails to retrieve")
):
    """
    Fetches the latest unread emails directly from Gmail via IMAP SSL (no GCP required).
    """
    return gmail_service.fetch_unread_emails(max_count=max_count)


@router.get("/summary", response_model=EmailSummaryResponse)
def get_email_summary(
    max_count: int = Query(5, ge=1, le=20, description="Max emails to summarize")
):
    """
    Analyzes unread emails and produces an executive summary for your briefing.
    """
    return gmail_service.summarize_inbox(max_count=max_count)
