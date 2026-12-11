"""Outbox consumers for the agents module: system events can start EVENT-triggered agent schedules."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.events.models import OutboxEvent
from app.events.outbox import handles
from app.modules.agents.service import TRIGGERABLE_EVENTS, on_triggerable_event


@handles(*TRIGGERABLE_EVENTS)
async def start_triggered_agents(db: AsyncSession, payload: dict[str, Any], ev: OutboxEvent) -> None:
    await on_triggerable_event(db, ev.event_type, payload, ev.id)
