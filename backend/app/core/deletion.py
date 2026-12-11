"""Safe deletes for admin records.

A record can be deleted only when nothing else still depends on it. Otherwise the delete is refused with a 409 that
says exactly what uses it and what to do instead (archive, deactivate or reassign), so financial history, receipts
and customers' downloads are never broken. The database's RESTRICT foreign keys enforce the same rule underneath.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict


async def usage(db: AsyncSession, checks: dict[str, tuple[str, dict[str, Any]]]) -> dict[str, int]:
    """Run each `label: (count SQL, params)` check; return the labels still in use with their counts."""
    out: dict[str, int] = {}
    for label, (sql, params) in checks.items():
        n = int(await db.scalar(text(sql), params) or 0)
        if n:
            out[label] = n
    return out


def _singular(label: str) -> str:
    if label.endswith("ies"):
        return label[:-3] + "y"
    return label[:-1] if label.endswith("s") else label


def refuse_if_used(thing: str, uses: dict[str, int], advice: str) -> None:
    if not uses:
        return
    listed = ", ".join(f"{n} {label if n != 1 else _singular(label)}" for label, n in uses.items())
    raise Conflict(f"This {thing} can't be deleted because it is still used by {listed}. {advice}",
                   code="IN_USE", details={"in_use_by": uses})
