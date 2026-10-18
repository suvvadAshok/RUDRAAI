import email
from email.header import decode_header
import imaplib
import re

from app.core.config import settings
from app.core.logger import logger
from app.schemas.email import EmailInboxStatus, EmailItem, EmailSummaryResponse
from app.services.ollama_service import ollama_service


def _decode_header_str(val: str | None) -> str:
    """Decodes MIME encoded header strings to clean UTF-8 text."""
    if not val:
        return "No Subject"
    try:
        fragments = decode_header(val)
        parts = []
        for frag, enc in fragments:
            if isinstance(frag, bytes):
                parts.append(frag.decode(enc or "utf-8", errors="replace"))
            else:
                parts.append(str(frag))
        return "".join(parts).strip()
    except Exception:
        return str(val)


def _extract_snippet(msg: email.message.Message, max_len: int = 160) -> str:
    """Extracts first few lines of text from multipart or plain email."""
    body = ""
    try:
        if msg.is_multipart():
            for part in msg.walk():
                ctype = part.get_content_type()
                cdispo = str(part.get("Content-Disposition") or "")
                if ctype == "text/plain" and "attachment" not in cdispo:
                    payload = part.get_payload(decode=True)
                    if payload:
                        charset = part.get_content_charset() or "utf-8"
                        body = payload.decode(charset, errors="replace")
                        break
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                charset = msg.get_content_charset() or "utf-8"
                body = payload.decode(charset, errors="replace")
    except Exception:
        pass

    clean = " ".join(re.sub(r"<[^>]+>", " ", body).split())
    return clean[:max_len]


class GmailService:
    def __init__(self):
        self.host = "imap.gmail.com"
        self.port = 993

    def _get_credentials(self) -> tuple[str, str]:
        from dotenv import dotenv_values
        from app.core.config import ENV_FILE, ROOT_ENV_FILE

        email_addr = (settings.GMAIL_EMAIL or "").strip()
        pwd = (settings.GMAIL_APP_PASSWORD or "").strip()

        # Fallback to direct file inspection if cached settings are empty
        if not (email_addr and pwd):
            for p in [ENV_FILE, ROOT_ENV_FILE]:
                if p.exists():
                    v = dotenv_values(str(p))
                    if not email_addr:
                        email_addr = (v.get("GMAIL_EMAIL") or "").strip()
                    if not pwd:
                        pwd = (v.get("GMAIL_APP_PASSWORD") or "").strip()

        pwd = pwd.replace(" ", "").strip()
        return email_addr, pwd

    def is_configured(self) -> bool:
        """Returns True if user has supplied both Gmail email and App Password."""
        email_addr, pwd = self._get_credentials()
        return bool(email_addr and pwd)

    def get_inbox_status(self) -> EmailInboxStatus:
        """Checks connection and counts total unread emails."""
        if not self.is_configured():
            return EmailInboxStatus(
                configured=False,
                email_address=None,
                unread_count=0,
                status_message="Gmail not configured. Add GMAIL_EMAIL and GMAIL_APP_PASSWORD in .env",
            )

        email_addr, pwd = self._get_credentials()
        try:
            with imaplib.IMAP4_SSL(self.host, self.port, timeout=8.0) as mail:
                mail.login(email_addr, pwd)
                mail.select("INBOX", readonly=True)
                status, data = mail.search(None, "UNSEEN")
                if status == "OK" and data and data[0]:
                    unread_ids = data[0].split()
                    count = len(unread_ids)
                else:
                    count = 0
                return EmailInboxStatus(
                    configured=True,
                    email_address=email_addr,
                    unread_count=count,
                    status_message=f"Connected. {count} unread emails in Inbox.",
                )
        except imaplib.IMAP4.error as e:
            logger.warning(f"Gmail IMAP authentication error: {e}")
            return EmailInboxStatus(
                configured=True,
                email_address=email_addr,
                unread_count=0,
                status_message="Authentication failed. Verify your Google App Password.",
            )
        except Exception as e:
            logger.warning(f"Gmail connection failed: {e}")
            return EmailInboxStatus(
                configured=True,
                email_address=email_addr,
                unread_count=0,
                status_message=f"Connection error: {str(e)}",
            )

    def fetch_unread_emails(self, max_count: int = 5) -> list[EmailItem]:
        """Fetches latest unread emails over IMAP SSL without GCP."""
        if not self.is_configured():
            return []

        email_addr, pwd = self._get_credentials()
        emails: list[EmailItem] = []
        try:
            with imaplib.IMAP4_SSL(self.host, self.port, timeout=12.0) as mail:
                mail.login(email_addr, pwd)
                mail.select("INBOX", readonly=True)
                status, data = mail.search(None, "UNSEEN")
                if status != "OK" or not data or not data[0]:
                    return []

                msg_ids = data[0].split()
                # Get latest unread emails (reverse order)
                target_ids = msg_ids[-max_count:]
                target_ids.reverse()

                for m_id in target_ids:
                    res_status, msg_data = mail.fetch(m_id, "(RFC822)")
                    if res_status != "OK" or not msg_data:
                        continue

                    raw_bytes = None
                    for response_part in msg_data:
                        if isinstance(response_part, tuple):
                            raw_bytes = response_part[1]
                            break

                    if not raw_bytes:
                        continue

                    parsed = email.message_from_bytes(raw_bytes)
                    subject = _decode_header_str(parsed.get("Subject"))
                    sender = _decode_header_str(parsed.get("From"))
                    date_str = parsed.get("Date", "")
                    snippet = _extract_snippet(parsed)

                    emails.append(
                        EmailItem(
                            id=m_id.decode("utf-8", errors="ignore"),
                            subject=subject,
                            sender=sender,
                            date=date_str,
                            snippet=snippet,
                            is_unread=True,
                        )
                    )
        except Exception as e:
            logger.warning(f"Failed to fetch unread emails: {e}")

        return emails

    def summarize_inbox(self, max_count: int = 5) -> EmailSummaryResponse:
        """Fetches unread emails and produces an executive briefing summary."""
        if not self.is_configured():
            return EmailSummaryResponse(
                status="unconfigured",
                configured=False,
                unread_count=0,
                emails=[],
                executive_summary="Gmail is not configured. Add GMAIL_EMAIL and GMAIL_APP_PASSWORD in .env to enable inbox digestion.",
                spoken_summary="Gmail account is not connected.",
            )

        emails = self.fetch_unread_emails(max_count=max_count)
        unread_count = len(emails)

        if unread_count == 0:
            return EmailSummaryResponse(
                status="success",
                configured=True,
                unread_count=0,
                emails=[],
                executive_summary="Inbox zero! You have no unread emails pending.",
                spoken_summary="Your inbox is clear, Sir. No unread emails.",
            )

        # Build list for Ollama synthesis
        email_lines = []
        for i, em in enumerate(emails, 1):
            email_lines.append(f"{i}. From: {em.sender} | Subject: {em.subject} | Preview: {em.snippet[:80]}")

        combined_text = "\n".join(email_lines)

        # Fallback summary
        top_senders = ", ".join([em.sender.split("<")[0].strip() for em in emails[:3]])
        executive_summary = (
            f"You have {unread_count} unread emails pending.\n"
            f"Top messages from: {top_senders}.\n\n"
            + "\n".join([f"• **{em.subject}** (from {em.sender.split('<')[0].strip()})" for em in emails])
        )
        spoken_summary = (
            f"Sir, you have {unread_count} unread emails. "
            f"Latest message from {emails[0].sender.split('<')[0].strip()} regarding {emails[0].subject}."
        )

        # Optional LLM refinement
        try:
            if ollama_service.is_connected():
                prompt = (
                    f"You are J.A.R.V.I.S. Summarize the following unread inbox emails into a 2-sentence executive summary.\n"
                    f"Highlight urgent messages vs routine updates. Address the user as 'Sir'.\n\n"
                    f"{combined_text}"
                )
                resp = ollama_service.client.chat(
                    model=ollama_service.get_active_model(),
                    messages=[{"role": "user", "content": prompt}],
                    options={"num_predict": 90, "temperature": 0.5},
                )
                llm_summary = resp["message"]["content"].strip()
                if len(llm_summary) > 20:
                    spoken_summary = llm_summary
        except Exception as e:
            logger.debug(f"LLM email summary refinement skipped: {e}")

        return EmailSummaryResponse(
            status="success",
            configured=True,
            unread_count=unread_count,
            emails=emails,
            executive_summary=executive_summary,
            spoken_summary=spoken_summary,
        )


gmail_service = GmailService()
