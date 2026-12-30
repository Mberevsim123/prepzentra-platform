"""Publishing races: duplicates, and a source withdrawn while its question is being published."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from app.modules.question_bank.models import Question
from tests.db import SessionLocal
from tests.integration.test_question_bank import (  # noqa: F401  (fixtures)
    ORIGINAL,
    QB,
    add_question,
    add_source,
    check,
    exam,
    publish,
    staff,
)


def test_identical_questions_published_at_once_leave_one(client, exam, staff):  # noqa: F811
    source_id = add_source(staff, ORIGINAL)
    ids = [add_question(staff["author"], exam, source_id).json()["id"] for _ in range(4)]
    for qid in ids:
        assert check(staff["reviewer"], qid).status_code == 201
    with ThreadPoolExecutor(4) as pool:
        codes = sorted(r.status_code for r in pool.map(lambda q: publish(staff["reviewer"], q), ids))
    assert codes == [200, 409, 409, 409]


def test_withdrawing_a_source_during_publication_leaves_nothing_published(client, exam, staff):  # noqa: F811
    source_id = add_source(staff, ORIGINAL)
    ids = []
    for n in range(4):
        qid = add_question(staff["author"], exam, source_id, {"stem": f"What is 7 x 8? ({n})"}).json()["id"]
        check(staff["reviewer"], qid)
        ids.append(qid)
    with ThreadPoolExecutor(5) as pool:
        work = [pool.submit(publish, staff["reviewer"], q) for q in ids]
        work.append(pool.submit(staff["reviewer"].post, f"{QB}/sources/{source_id}/withdraw", {"reason": "rights lost"}))
        codes = [f.result().status_code for f in work]
    assert codes[-1] == 200 and set(codes[:-1]) <= {200, 409}
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Question).where(Question.status == "PUBLISHED")) == 0
