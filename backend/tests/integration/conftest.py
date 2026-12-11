"""Integration fixtures shared across test modules."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.integrations.ai.gateway import Gateway, set_gateway
from app.integrations.ai.memory_provider import MemoryProvider
from tests.agents_support import reset_agents


@pytest.fixture
def ai(monkeypatch):
    """Agents enabled, catalogue reset, and a scripted provider: `ai.script.extend([...])` per test."""
    monkeypatch.setattr(settings, "AGENTS_ENABLED", True)
    reset_agents()
    provider = MemoryProvider()
    set_gateway(Gateway([provider]))
    yield provider
    set_gateway(None)
