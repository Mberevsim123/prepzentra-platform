from __future__ import annotations

import contextvars
import uuid

_correlation_id: contextvars.ContextVar[str | None] = contextvars.ContextVar("correlation_id", default=None)


def get_correlation_id() -> str:
    cid = _correlation_id.get()
    return cid or "-"


def set_correlation_id(value: str | None = None) -> contextvars.Token:
    return _correlation_id.set(value or uuid.uuid4().hex)


def reset_correlation_id(token: contextvars.Token) -> None:
    _correlation_id.reset(token)
