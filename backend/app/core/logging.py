"""Structured JSON logging with secret redaction (plan §17.3)."""

from __future__ import annotations

import json
import logging
import re
import sys
from typing import Any

from app.core.request_context import get_correlation_id

SERVICE_NAME = "prepzendra-backend"

_SENSITIVE_KEYS = re.compile(
    r"(pass(word)?|secret|token|authorization|cookie|api[_-]?key|card|cvv|pan|otp|mfa_code|signature|idempotency_key)",
    re.IGNORECASE,
)
_SENSITIVE_VALUES = [
    re.compile(r"sk_(live|test)_[A-Za-z0-9]+"),
    re.compile(r"\b\d{13,19}\b"),  # possible card numbers
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
]


def redact(value: Any, key: str | None = None) -> Any:
    if key and _SENSITIVE_KEYS.search(key):
        return "[REDACTED]"
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        for pattern in _SENSITIVE_VALUES:
            value = pattern.sub("[REDACTED]", value)
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "severity": record.levelname,
            "service": SERVICE_NAME,
            "module": record.name,
            "correlation_id": get_correlation_id(),
            "message": redact(record.getMessage()),
        }
        fields = getattr(record, "fields", None)
        if fields:
            payload.update(redact(fields))
        if record.exc_info:
            payload["error"] = self.formatException(record.exc_info).splitlines()[-1][:500]
        return json.dumps(payload, default=str)


class StructLogger:
    """Tiny wrapper giving `log.info("event", key=value)` semantics on stdlib logging."""

    def __init__(self, name: str) -> None:
        self._log = logging.getLogger(name)

    def _emit(self, level: int, event: str, exc_info: Any = None, **fields: Any) -> None:
        if self._log.isEnabledFor(level):
            self._log.log(level, event, exc_info=exc_info, extra={"fields": fields})

    def debug(self, event: str, **f: Any) -> None:
        self._emit(logging.DEBUG, event, **f)

    def info(self, event: str, **f: Any) -> None:
        self._emit(logging.INFO, event, **f)

    def warning(self, event: str, **f: Any) -> None:
        self._emit(logging.WARNING, event, **f)

    def error(self, event: str, exc_info: Any = None, **f: Any) -> None:
        self._emit(logging.ERROR, event, exc_info=exc_info, **f)


def get_logger(name: str) -> StructLogger:
    return StructLogger(name)


def configure_logging(level: str = "INFO", json_output: bool = True) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter() if json_output else logging.Formatter("%(levelname)s %(name)s %(message)s"))
    root.addHandler(handler)
    root.setLevel(level.upper())
    for noisy in ("uvicorn.access", "httpx", "botocore", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
