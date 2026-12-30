"""Many workers at once: each topic is planned once and each job runs once."""

from __future__ import annotations

import asyncio

import pytest

from app.core.config import settings
from app.integrations.ai.gateway import set_gateway
from app.modules.question_generation import pipeline
from tests.agents_support import reset_agents
from tests.db import run
from tests.helpers import make_staff
from tests.question_ai import add_syllabus, install, seed_maths, sql, switch, tick


@pytest.fixture
def ai(monkeypatch):
    monkeypatch.setattr(settings, "AGENTS_ENABLED", True)
    reset_agents()
    yield install()
    set_gateway(None)


def test_eight_workers_do_the_work_once(client, ai):
    owner, ids = make_staff(client, ["super_admin"]), seed_maths()
    add_syllabus(owner, ids)
    tick()
    switch(owner, ids)

    async def all_at_once():
        return await asyncio.gather(*(pipeline.run_jobs() for _ in range(8)))

    ran = run(all_at_once())
    assert sum(ran) == 2 and len(ai[0].seen("GENERATE")) == 2
    assert sql("SELECT count(*) FROM questions WHERE status = 'PUBLISHED'")[0][0] == 10
    assert sql("SELECT max(runs) FROM question_jobs")[0][0] == 1
