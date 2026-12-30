"""Practice test helpers: a small published bank, and candidates with a subscription."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from app.core.time import utcnow
from app.modules.academic.models import Topic
from app.modules.question_bank.models import (
    ExamPaper,
    Question,
    QuestionSource,
    QuestionValidation,
    QuestionVersion,
)
from tests.db import SessionLocal
from tests.helpers import ApiUser, create_user, make_customer
from tests.question_ai import seed_maths, sql
from tests.subscriptions import buy, make_plan

P = "/practice"


def build_bank(topics: dict[str, int], *, paper: int = 0) -> dict[str, Any]:
    """JAMB Mathematics: `topics` maps a topic name to a number of questions. The right option is always stored as B."""
    ids = seed_maths()
    staff, checker = create_user(), create_user()
    with SessionLocal() as db:
        source = QuestionSource(title="Bank", rights_holder="PrepZentra", licence="CC-BY-4.0", source_url="https://example.org",
                                attribution="Example, CC BY 4.0", status="APPROVED", created_by=staff, reviewed_by=checker,
                                reviewed_at=utcnow())
        db.add(source)
        exam, subject = uuid.UUID(ids["examination_id"]), uuid.UUID(ids["subject_id"])
        exam_paper = ExamPaper(examination_id=exam, subject_id=subject, year=2020, created_by=staff)
        db.add(exam_paper)
        db.flush()
        wanted = [(name, n, None) for name, count in topics.items() for n in range(count)]
        wanted += [("Paper topic", n, n + 1) for n in range(paper)]
        made: dict[str, uuid.UUID] = {}
        for name, n, number in wanted:
            if name not in made:
                topic = Topic(subject_id=subject, code=name.upper().replace(" ", "-"), name=name)
                db.add(topic)
                db.flush()
                made[name] = topic.id
            q = Question(id=uuid.uuid4(), examination_id=exam, subject_id=subject, topic_id=made[name], source_id=source.id,
                         origin="PAST" if number else "PRACTICE", created_with="HUMAN", created_by=staff,
                         paper_id=exam_paper.id if number else None, paper_number=number)
            db.add(q)
            db.flush()
            five = "five" if number == 1 else None
            v = QuestionVersion(id=uuid.uuid4(), question_id=q.id, number=1, stem=f"{name} question {n}", option_a="wrong one",
                                option_b="right", option_c="wrong two", option_d="wrong three", option_e=five,
                                correct_option="B", explanation=f"SECRET because {name} {n}", created_by=staff,
                                difficulty=("EASY", "MEDIUM", "HARD")[n % 3], fingerprint=uuid.uuid4().hex)
            db.add(v)
            db.flush()
            c = QuestionValidation(id=uuid.uuid4(), version_id=v.id, validator_id=checker, chosen_option="B", method="HUMAN",
                                   single_answer=True, explanation_correct=True, passed=True, owner_validated=False)
            db.add(c)
            db.flush()
            q.status, q.published_version_id, q.published_validation_id = "PUBLISHED", v.id, c.id
            q.published_passed, q.published_fingerprint = True, v.fingerprint
        db.commit()
        return {**ids, "topics": {k: str(v) for k, v in made.items()}, "paper_id": str(exam_paper.id),
                "source_id": str(source.id)}


def session_size(n: int) -> None:
    sql("UPDATE exam_practice_settings SET session_size = :n", n=n)


def subscriber(client, owner: ApiUser, plan: dict | None = None) -> ApiUser:
    customer = make_customer(client)
    buy(client, customer, plan or make_plan(owner))
    return customer


def begin(user: ApiUser, bank: dict[str, Any], expect: int = 201, **extra: Any) -> dict[str, Any]:
    r = user.post(f"{P}/sessions", {"examination_id": bank["examination_id"], "subject_id": bank["subject_id"], **extra})
    assert r.status_code == expect, r.text
    return r.json()


def look(user: ApiUser, session: dict[str, Any], position: int, expect: int = 200) -> dict[str, Any]:
    r = user.get(f"{P}/sessions/{session['id']}/questions/{position}")
    assert r.status_code == expect, r.text
    return r.json()


def letter(question: dict[str, Any], *, right: bool = True) -> str:
    return next(o["label"] for o in question["options"] if (o["text"] == "right") is right)


def respond(user: ApiUser, session: dict[str, Any], position: int, *, right: bool = True, expect: int = 200) -> dict[str, Any]:
    choice = letter(look(user, session, position), right=right)
    r = user.put(f"{P}/sessions/{session['id']}/questions/{position}/answer", {"option": choice})
    assert r.status_code == expect, r.text
    return r.json()


def code(body: dict[str, Any]) -> str:
    return body["error"]["code"]


def question_ids() -> list[str]:
    with SessionLocal() as db:
        return [str(i) for i in db.scalars(select(Question.id))]
