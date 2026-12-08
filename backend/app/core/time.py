from datetime import UTC, datetime


def utcnow() -> datetime:
    """Timezone-aware UTC now. All persisted timestamps are UTC (plan §6.1)."""
    return datetime.now(UTC)
