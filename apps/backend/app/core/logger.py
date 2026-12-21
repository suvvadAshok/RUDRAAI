import logging

from app.observability.redaction import SecretRedactionFilter

LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
)

logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
)

_redaction_filter = SecretRedactionFilter()

# Attach secret redaction across root, rudra, and httpx handlers so tokens never leak to logs
for _logger_name in ("", "rudra", "httpx", "httpcore"):
    _lg = logging.getLogger(_logger_name)
    _lg.addFilter(_redaction_filter)
    for _handler in _lg.handlers:
        _handler.addFilter(_redaction_filter)

logger = logging.getLogger("rudra")
