"""Logging configuration with a redaction filter.

Adzuna authenticates with ``app_id``/``app_key`` query parameters, so request URLs contain
secrets. The filter scrubs them (and Gemini/Anthropic keys) from every log record, including
messages emitted by httpx.
"""

from __future__ import annotations

import logging
import re

_REDACTIONS = [
    (re.compile(r"(app_(?:id|key)=)[^&\s\"']+", re.IGNORECASE), r"\1***"),
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]+"), "sk-ant-***"),
    (re.compile(r"AIza[0-9A-Za-z_\-]{20,}"), "AIza***"),  # Google / Gemini API keys
    (re.compile(r"AQ\.[0-9A-Za-z_\-]{20,}"), "AQ.***"),  # Google access-token style keys
    (re.compile(r"(jooble\.org/api/)[^/\s\"'?]+", re.IGNORECASE), r"\1***"),  # any country host  # Jooble key in URL path
    (re.compile(r"(x-api-key[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+", re.IGNORECASE), r"\1***"),
]


def redact(text: str) -> str:
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        message = record.getMessage()
        cleaned = redact(message)
        if cleaned != message:
            record.msg = cleaned
            record.args = None
        return True


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    handler.addFilter(RedactingFilter())

    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    # httpx logs full URLs (with credentials) at INFO; keep it at WARNING.
    # httpx 0.29 logs as "httpx2"; the redaction filter still applies if anything slips through.
    for name in ("httpx", "httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
