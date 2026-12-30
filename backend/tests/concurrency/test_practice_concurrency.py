"""Simultaneous requests from one candidate: one session, one answer, one score."""

from __future__ import annotations

import asyncio
import uuid

import pytest

from app.core.config import settings
from app.core.database import SessionLocal as AsyncSession
from app.core.exceptions import AppError
from app.modules.practice import service
from app.modules.practice.schemas import SessionIn
from tests.db import run
from tests.helpers import make_staff
from tests.practice import begin, build_bank, session_size, subscriber
from tests.question_ai import sql


@pytest.fixture
def ready(client):
    bank = build_bank({"Algebra": 12})
    session_size(5)
    return bank, subscriber(client, make_staff(client, ["super_admin"]))


async def attempt(call):
    async with AsyncSession() as db:
        try:
            return await call(db)
        except AppError as exc:
            return exc.code


def together(*calls):
    async def main():
        return await asyncio.gather(*(attempt(c) for c in calls))

    return run(main())


def test_one_session_from_ten_starts(ready):
    bank, ada = ready
    data = SessionIn(examination_id=bank["examination_id"], subject_id=bank["subject_id"])
    out = together(*[lambda db: service.start(db, ada.user_id, data)] * 10)
    assert sum(isinstance(r, dict) for r in out) == 1 and out.count("SESSION_IN_PROGRESS") == 9
    assert sql("SELECT count(*) FROM practice_items")[0][0] == 5


def test_only_the_first_of_four_different_answers_counts(ready):
    bank, ada = ready
    sid = uuid.UUID(begin(ada, bank)["id"])
    out = together(*[lambda db, o=o: service.answer(db, ada.user_id, sid, 1, o) for o in "ABCD"])
    accepted = [r for r in out if isinstance(r, dict)]
    assert len(accepted) == 1 and out.count("ALREADY_ANSWERED") == 3
    assert sql("SELECT is_correct FROM practice_items WHERE position = 1")[0][0] == accepted[0]["result"]["correct"]


def test_answers_and_finish_together_give_one_consistent_score(ready):
    bank, ada = ready
    sid = uuid.UUID(begin(ada, bank)["id"])
    together(*[lambda db, n=n: service.answer(db, ada.user_id, sid, n, "A") for n in range(1, 6)],
             lambda db: service.finish(db, ada.user_id, sid))
    score, answered = sql("SELECT score, answered FROM practice_sessions")[0]
    assert (score, answered) == tuple(sql("SELECT count(*) FILTER (WHERE is_correct), count(chosen_option) FROM practice_items")[0])


def test_daily_limit_holds_across_parallel_starts(ready, monkeypatch):
    bank, ada = ready
    monkeypatch.setattr(settings, "PRACTICE_DAILY_QUESTIONS", 5)
    data = SessionIn(examination_id=bank["examination_id"], subject_id=bank["subject_id"])

    async def start_and_finish(db):
        s = await service.start(db, ada.user_id, data)
        return await service.finish(db, ada.user_id, s["id"])

    together(*[start_and_finish] * 6)
    assert sql("SELECT sum(total) FROM practice_sessions")[0][0] == 5
