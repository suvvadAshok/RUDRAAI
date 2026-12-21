import base64
import concurrent.futures
import email
from email.header import decode_header
import imaplib
import quopri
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


def _clean_body_snippet(content_bytes: bytes, max_len: int = 160) -> str:
    """Extracts and sanitizes a short snippet from MIME body bytes without downloading attachments."""
    if not content_bytes:
        return ""
    try:
        raw_text = content_bytes.decode("utf-8", errors="replace")
    except Exception:
        raw_text = str(content_bytes)

    # Decode base64 if the snippet payload is base64 encoded
    stripped = raw_text.strip()
    try:
        if len(stripped) > 20 and not any(c in stripped[:40] for c in " \t\r\n<"):
            decoded = base64.b64decode(stripped, validate=False).decode("utf-8", errors="replace")
            raw_text = decoded
    except Exception:
        pass

    # Decode quoted-printable if applicable
    try:
        raw_text = quopri.decodestring(raw_text.encode("utf-8", errors="ignore")).decode("utf-8", errors="replace")
    except Exception:
        pass

    # Strip MIME boundaries & internal headers
    raw_text = re.sub(r"--[A-Za-z0-9_-]+", " ", raw_text)
    raw_text = re.sub(r"Content-(Type|Transfer-Encoding|Disposition):[^\n]+", " ", raw_text, flags=re.IGNORECASE)
    raw_text = re.sub(r"<[^>]+>", " ", raw_text)
    cleaned = " ".join(raw_text.split())
    return cleaned[:max_len]


class GmailService:
    def __init__(self):
        self.host = "imap.gmail.com"
        self.port = 993
        self.socket_timeout = 20.0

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
        """Checks connection and counts total unread emails in sub-second time using IMAP STATUS."""
        if not self.is_configured():
            return EmailInboxStatus(
                configured=False,
                email_address=None,
                unread_count=0,
                status_message="Gmail not configured. Add GMAIL_EMAIL and GMAIL_APP_PASSWORD in .env",
            )

        email_addr, pwd = self._get_credentials()
        try:
            with imaplib.IMAP4_SSL(self.host, self.port, timeout=self.socket_timeout) as mail:
                mail.login(email_addr, pwd)
                status, data = mail.status("INBOX", "(MESSAGES UNSEEN)")
                count = 0
                if status == "OK" and data and data[0]:
                    raw = data[0].decode("utf-8", errors="ignore")
                    m = re.search(r"UNSEEN\s+(\d+)", raw)
                    if m:
                        count = int(m.group(1))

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

    def _parse_fetch_items(self, fetch_data: list) -> dict[int, dict]:
        """Parses batch IMAP fetch items into structured message dictionaries."""
        parsed_msgs: dict[int, dict] = {}
        current_seq: int | None = None

        for item in fetch_data:
            if isinstance(item, tuple):
                header_line = item[0].decode("utf-8", errors="ignore")
                payload = item[1]

                m = re.search(r"^\s*(\d+)\s+", header_line)
                if m:
                    current_seq = int(m.group(1))

                if current_seq is not None:
                    if current_seq not in parsed_msgs:
                        parsed_msgs[current_seq] = {
                            "id": str(current_seq),
                            "is_unseen": False,
                            "subject": "No Subject",
                            "sender": "Unknown",
                            "date": "",
                            "snippet": "",
                        }

                    if "FLAGS" in header_line:
                        parsed_msgs[current_seq]["is_unseen"] = "\\Seen" not in header_line

                    if "RFC822.HEADER" in header_line:
                        parsed_header = email.message_from_bytes(payload)
                        parsed_msgs[current_seq]["subject"] = _decode_header_str(parsed_header.get("Subject"))
                        parsed_msgs[current_seq]["sender"] = _decode_header_str(parsed_header.get("From"))
                        parsed_msgs[current_seq]["date"] = parsed_header.get("Date", "")

                    if "BODY[1]" in header_line or "BODY[" in header_line:
                        snip = _clean_body_snippet(payload)
                        if snip and not parsed_msgs[current_seq]["snippet"]:
                            parsed_msgs[current_seq]["snippet"] = snip
            elif isinstance(item, bytes):
                raw = item.decode("utf-8", errors="ignore")
                if current_seq is not None and "FLAGS" in raw:
                    parsed_msgs[current_seq]["is_unseen"] = "\\Seen" not in raw

        return parsed_msgs

    def fetch_unread_emails(self, max_count: int = 5) -> list[EmailItem]:
        """Fetches latest unread emails via lightweight headers and body peek without multi-MB attachments."""
        if not self.is_configured():
            return []

        email_addr, pwd = self._get_credentials()
        emails: list[EmailItem] = []
        try:
            with imaplib.IMAP4_SSL(self.host, self.port, timeout=self.socket_timeout) as mail:
                mail.login(email_addr, pwd)

                # Check total messages and unseen count
                status, status_data = mail.status("INBOX", "(MESSAGES UNSEEN)")
                total_msgs = 0
                unseen_count = 0
                if status == "OK" and status_data and status_data[0]:
                    raw_status = status_data[0].decode("utf-8", errors="ignore")
                    m_tot = re.search(r"MESSAGES\s+(\d+)", raw_status)
                    m_uns = re.search(r"UNSEEN\s+(\d+)", raw_status)
                    total_msgs = int(m_tot.group(1)) if m_tot else 0
                    unseen_count = int(m_uns.group(1)) if m_uns else 0

                if total_msgs == 0 or unseen_count == 0:
                    return []

                mail.select("INBOX", readonly=True)

                # Tier 1: Fast end-of-mailbox window fetch
                window_size = min(total_msgs, max(max_count * 5, 30))
                start_seq = max(1, total_msgs - window_size + 1)
                range_str = f"{start_seq}:{total_msgs}"

                res_status, fetch_data = mail.fetch(
                    range_str, "(FLAGS RFC822.HEADER BODY.PEEK[1]<0.600>)"
                )
                if res_status == "OK" and fetch_data:
                    parsed_msgs = self._parse_fetch_items(fetch_data)
                    for seq in sorted(parsed_msgs.keys(), reverse=True):
                        d = parsed_msgs[seq]
                        if d["is_unseen"]:
                            emails.append(
                                EmailItem(
                                    id=d["id"],
                                    subject=d["subject"],
                                    sender=d["sender"],
                                    date=d["date"],
                                    snippet=d["snippet"] or d["subject"],
                                    is_unread=True,
                                )
                            )
                            if len(emails) >= max_count:
                                break

                # Tier 2: Fallback to targeted UNSEEN search if window had fewer than requested
                if len(emails) < max_count and len(emails) < unseen_count:
                    search_status, search_data = mail.search(None, "UNSEEN")
                    if search_status == "OK" and search_data and search_data[0]:
                        msg_ids = search_data[0].split()
                        target_ids = msg_ids[-max_count:]
                        target_ids.reverse()
                        id_set = b",".join(target_ids)
                        s, targeted_data = mail.fetch(
                            id_set, "(FLAGS RFC822.HEADER BODY.PEEK[1]<0.600>)"
                        )
                        if s == "OK" and targeted_data:
                            parsed_targeted = self._parse_fetch_items(targeted_data)
                            emails = []
                            for seq in sorted(parsed_targeted.keys(), reverse=True):
                                d = parsed_targeted[seq]
                                emails.append(
                                    EmailItem(
                                        id=d["id"],
                                        subject=d["subject"],
                                        sender=d["sender"],
                                        date=d["date"],
                                        snippet=d["snippet"] or d["subject"],
                                        is_unread=True,
                                    )
                                )
                                if len(emails) >= max_count:
                                    break
        except Exception as e:
            logger.warning(f"Failed to fetch unread emails: {e}")

        return emails

    def summarize_inbox(self, max_count: int = 5, use_llm: bool = True) -> EmailSummaryResponse:
        """Fetches unread emails and produces an executive briefing summary with timeout resilience."""
        if not self.is_configured():
            return EmailSummaryResponse(
                status="unconfigured",
                configured=False,
                unread_count=0,
                emails=[],
                executive_summary="Gmail is not configured. Add GMAIL_EMAIL and GMAIL_APP_PASSWORD in .env to enable inbox digestion.",
                spoken_summary="Gmail account is not connected.",
            )

        status_info = self.get_inbox_status()
        unread_count = status_info.unread_count

        if unread_count == 0:
            return EmailSummaryResponse(
                status="success",
                configured=True,
                unread_count=0,
                emails=[],
                executive_summary="Inbox zero! You have no unread emails pending.",
                spoken_summary="Your inbox is clear, Sir. No unread emails.",
            )

        emails = self.fetch_unread_emails(max_count=max_count)
        if not emails:
            return EmailSummaryResponse(
                status="success",
                configured=True,
                unread_count=unread_count,
                emails=[],
                executive_summary=f"You have {unread_count} unread emails pending in your inbox.",
                spoken_summary=f"Sir, you have {unread_count} unread emails pending.",
            )

        # Build clean formatted list
        email_lines = []
        for i, em in enumerate(emails, 1):
            clean_sender = em.sender.split("<")[0].strip().replace('"', "")
            email_lines.append(f"{i}. From: {clean_sender} | Subject: {em.subject} | Preview: {em.snippet[:80]}")

        combined_text = "\n".join(email_lines)

        def _clean_name(name: str) -> str:
            return name.split("<")[0].strip().replace('"', '')

        top_senders = ", ".join([_clean_name(em.sender) for em in emails[:3]])
        email_bullet_points = [f"• **{em.subject}** (from {_clean_name(em.sender)})" for em in emails]
        executive_summary = (
            f"You have {unread_count} unread emails pending.\n"
            f"Top messages from: {top_senders}.\n\n"
            + "\n".join(email_bullet_points)
        )
        first_sender = _clean_name(emails[0].sender)
        spoken_summary = (
            f"Sir, you have {unread_count} unread emails. "
            f"Latest message from {first_sender} regarding {emails[0].subject}."
        )

        # Optional LLM refinement with real HTTP timeout (and non-blocking executor shutdown)
        if use_llm:
            executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
            try:
                if ollama_service.is_connected():
                    import ollama as _ollama

                    prompt = (
                        f"You are J.A.R.V.I.S. Summarize the following unread inbox emails into a 2-sentence executive summary.\n"
                        f"Highlight urgent messages vs routine updates. Address the user as 'Sir'.\n\n"
                        f"{combined_text}"
                    )

                    def _llm_call():
                        short_client = _ollama.Client(host=settings.OLLAMA_HOST, timeout=8.0)
                        resp = short_client.chat(
                            model=ollama_service.get_active_model(),
                            messages=[{"role": "user", "content": prompt}],
                            options={"num_predict": 50, "temperature": 0.3},
                        )
                        return resp["message"]["content"].strip()

                    future = executor.submit(_llm_call)
                    llm_summary = future.result(timeout=8.5)
                    if len(llm_summary) > 20:
                        spoken_summary = llm_summary
            except Exception as e:
                logger.debug(f"LLM email summary refinement skipped or timed out: {e}")
            finally:
                executor.shutdown(wait=False, cancel_futures=True)

        return EmailSummaryResponse(
            status="success",
            configured=True,
            unread_count=unread_count,
            emails=emails,
            executive_summary=executive_summary,
            spoken_summary=spoken_summary,
        )


gmail_service = GmailService()

