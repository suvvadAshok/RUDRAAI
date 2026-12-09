"""Explicit IST (UTC+05:30) timezone helper that works reliably on Linux cloud containers without OS tzdata."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def now_ist() -> datetime:
    """Returns the current date & time in Indian Standard Time (UTC+05:30) as a naive local datetime."""
    return datetime.now(IST).replace(tzinfo=None)
