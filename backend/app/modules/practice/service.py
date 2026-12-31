"""Practice rules.

- Every request for question content checks the candidate's subscription and that the session is theirs.
- The server marks answers. A learning answer is final once given; a mock answer can change until the mock ends.
- The right answer and explanation are sent only after a learning answer, or when a mock is finished.
- No AI is used here: practice works from published questions only.
"""

from __future__ import annotations

import json
import random
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import Conflict, Forbidden, NotFound, RateLimited
from app.core.logging import get_logger
from app.core.redis import get_redis
from app.core.time import utcnow
from app.modules.audit import service as audit
from app.modules.practice import repository as repo
from app.modules.practice.models import PracticeBookmark, PracticeItem, PracticeSession, QuestionReport
from app.modules.practice.schemas import ReportIn, ResolveIn, SessionIn
from app.modules.question_bank.repository import exam_subject_active
from app.modules.question_generation.models import PracticeSetting
from app.modules.subscriptions import access

log = get_logger(__name__)


async def _require_access(db: AsyncSession, user_id: uuid.UUID, examination_id: uuid.UUID) -> None:
    if not await access.has_access(db, user_id, examination_id):
        raise Forbidden("An active subscription is needed to practise for this examination.",
                        code="SUBSCRIPTION_REQUIRED")


# ------------------------------------------------------------------------------- choosing
SUBJECTS_KEY = "practice:subjects"


async def _subjects(db: AsyncSession) -> list[dict[str, Any]]:
    """The subject list with question counts, the same for everyone, so it is kept in Redis for a minute. Nothing about
    the candidate is in it, and starting a session always reads the database. Without Redis it is simply slower."""
    try:
        if (kept := await get_redis().get(SUBJECTS_KEY)) is not None:
            return json.loads(kept)
    except Exception as exc:  # noqa: BLE001 - a cache must never stop practice
        log.warning("practice_cache_unavailable", error=type(exc).__name__)
    rows = [{k: str(v) if isinstance(v, uuid.UUID) else v for k, v in r.items()} for r in await repo.subjects(db)]
    try:
        await get_redis().set(SUBJECTS_KEY, json.dumps(rows), ex=settings.PRACTICE_SUBJECTS_CACHE_SECONDS)
    except Exception as exc:  # noqa: BLE001
        log.warning("practice_cache_unavailable", error=type(exc).__name__)
    return rows


async def catalogue(db: AsyncSession) -> list[dict[str, Any]]:
    """Every examination and subject, for anyone. Says whether a subject has questions, not how many."""
    out: dict[str, dict[str, Any]] = {}
    for r in await _subjects(db):
        exam = out.setdefault(r["examination_id"], {
            "examination_id": r["examination_id"], "code": r["code"], "body": r["body"], "name": r["exam_name"],
            "subjects": []})
        exam["subjects"].append({"subject_id": r["subject_id"], "name": r["name"], "session_size": r["session_size"],
                                 "available": r["available"], "has_questions": r["available"] > 0,
                                 "mock_minutes": -(-r["session_size"] * r["mock_seconds_per_question"] // 60),
                                 "ready": r["available"] >= r["session_size"]})
    return list(out.values())


async def examinations(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    allowed = {str(a["examination_id"]): a["has_access"] for a in await access.my_access(db, user_id)}
    return [{**exam, "has_access": allowed.get(exam["examination_id"], False)} for exam in await catalogue(db)]


async def choices(db: AsyncSession, examination_id: uuid.UUID, subject_id: uuid.UUID) -> dict[str, Any]:
    if not await exam_subject_active(db, examination_id, subject_id):
        raise NotFound("Subject not found for this examination.")
    return {"topics": await repo.topic_choices(db, examination_id, subject_id),
            "papers": await repo.paper_choices(db, examination_id, subject_id)}


# ------------------------------------------------------------------------------- sessions
async def start(db: AsyncSession, user_id: uuid.UUID, data: SessionIn) -> dict[str, Any]:
    await _require_access(db, user_id, data.examination_id)
    if not await exam_subject_active(db, data.examination_id, data.subject_id):
        raise NotFound("Subject not found for this examination.")
    # One start at a time per candidate, so the daily limit cannot be passed by parallel requests.
    one_at_a_time = select(func.pg_advisory_xact_lock(func.hashtextextended(f"practice:{user_id}", 0)))
    await db.execute(one_at_a_time)
    await close_overdue(db, user_id)
    await db.execute(one_at_a_time)  # closing a mock commits, which lets go of the lock
    open_id = await db.scalar(select(PracticeSession.id).where(
        PracticeSession.user_id == user_id, PracticeSession.examination_id == data.examination_id,
        PracticeSession.subject_id == data.subject_id, PracticeSession.status == "ACTIVE"))
    if open_id:
        raise Conflict("You have an unfinished session in this subject. Continue it or finish it first.",
                       code="SESSION_IN_PROGRESS", details={"session_id": str(open_id)})
    setting = await db.get(PracticeSetting, (data.examination_id, data.subject_id))
    full = setting.session_size if setting else 40
    size = min(data.size or full, full)
    picked = await repo.pick(db, user_id, data, size)
    if not picked:
        raise Conflict("There are no questions for this choice yet.", code="NO_QUESTIONS")
    if data.mode == "MOCK" and not data.paper_id and len(picked) < full:
        raise Conflict("There are not enough questions for a full mock examination yet.", code="NOT_ENOUGH_QUESTIONS")
    now = utcnow()
    if await repo.served_since(db, user_id, now - timedelta(days=1)) + len(picked) > settings.PRACTICE_DAILY_QUESTIONS:
        raise RateLimited("You have reached today's practice limit. Please continue tomorrow.",
                          code="DAILY_PRACTICE_LIMIT")
    allowed = timedelta(seconds=(setting.mock_seconds_per_question if setting else 60) * len(picked))
    session = PracticeSession(id=uuid.uuid4(), user_id=user_id, examination_id=data.examination_id,
                              subject_id=data.subject_id, mode=data.mode, total=len(picked),
                              deadline_at=now + allowed if data.mode == "MOCK" else None)
    db.add(session)
    await db.flush()
    five = await _five_options(db, [q.published_version_id for q in picked])
    for position, q in enumerate(picked, 1):
        letters = "ABCDE" if q.published_version_id in five else "ABCD"
        # A real paper keeps its printed order. Practice questions are shuffled, so "the answer is C" cannot be shared.
        order = letters if q.origin == "PAST" else "".join(random.sample(letters, len(letters)))  # noqa: S311
        db.add(PracticeItem(session_id=session.id, position=position, question_id=q.id,
                            version_id=q.published_version_id, option_order=order))
    await db.commit()
    return await _detail(db, session)


async def _five_options(db: AsyncSession, version_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    from app.modules.question_bank.models import QuestionVersion

    return set((await db.scalars(select(QuestionVersion.id).where(
        QuestionVersion.id.in_(version_ids), QuestionVersion.option_e.is_not(None)))).all())


async def _load(db: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID, *, lock: bool = False) -> PracticeSession:
    """Another candidate's session looks the same as one that does not exist."""
    session = await repo.get_session(db, session_id, user_id, lock=lock)
    if session is None:
        raise NotFound("Practice session not found.")
    if session.status == "ACTIVE" and session.deadline_at and session.deadline_at <= utcnow():
        if not lock:
            session = await repo.get_session(db, session_id, user_id, lock=True)
        if session.status == "ACTIVE":
            await _complete(db, session)
            await db.commit()
    return session


async def _complete(db: AsyncSession, session: PracticeSession) -> None:
    """Marks the session. The caller holds its lock."""
    await db.flush()
    states = await repo.item_states(db, session.id)
    answered = [s for s in states if s.chosen_option]
    session.answered, session.score = len(answered), sum(1 for s in answered if s.is_correct)
    session.marked_out_of = len(answered) + sum(1 for s in states if not s.chosen_option and s.showable)
    session.status = "COMPLETED"
    session.finished_at = min(utcnow(), session.deadline_at) if session.deadline_at else utcnow()
    await db.flush()


def _revealed(session: PracticeSession, item: PracticeItem) -> bool:
    return session.status == "COMPLETED" or (session.mode == "LEARNING" and item.chosen_option is not None)


async def _detail(db: AsyncSession, session: PracticeSession) -> dict[str, Any]:
    show_marks = session.mode == "LEARNING" or session.status == "COMPLETED"

    def state(s: Any) -> str:
        if s.chosen_option is None:
            return "UNANSWERED" if s.showable else "REMOVED"
        if not show_marks:
            return "ANSWERED"
        return "CORRECT" if s.is_correct else "INCORRECT"

    columns = {c.key: getattr(session, c.key) for c in PracticeSession.__table__.columns}
    return {**columns, "server_time": utcnow(),
            "items": [{"position": s.position, "state": state(s)} for s in await repo.item_states(db, session.id)]}


async def get(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> dict[str, Any]:
    """Scores stay visible after a subscription ends; question content does not."""
    return await _detail(db, await _load(db, session_id, user_id))


async def finish(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> dict[str, Any]:
    session = await _load(db, session_id, user_id, lock=True)
    if session.status == "ACTIVE":
        await _complete(db, session)
        await db.commit()
    return await _detail(db, session)


# ------------------------------------------------------------------------------- questions and answers
def _shown(item: PracticeItem, stored: str | None) -> str | None:
    """The letter the candidate sees for a stored option."""
    return "ABCDE"[item.option_order.index(stored)] if stored else None


def _result(session: PracticeSession, item: PracticeItem, version: Any) -> dict[str, Any] | None:
    if not _revealed(session, item):
        return None
    return {"correct": item.is_correct, "correct_option": _shown(item, version.correct_option),
            "explanation": version.explanation}


async def _item(db: AsyncSession, session: PracticeSession, position: int) -> Any:
    await _require_access(db, session.user_id, session.examination_id)
    row = await repo.get_item(db, session, position)
    if row is None:
        raise NotFound("There is no such question in this session.")
    if not row.showable:
        raise Conflict("This question has been removed. Please go to the next one.", code="QUESTION_REMOVED")
    return row


async def question(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, position: int) -> dict[str, Any]:
    session = await _load(db, session_id, user_id)
    row = await _item(db, session, position)
    item, q, v = row.PracticeItem, row.Question, row.QuestionVersion
    return {
        "question_id": q.id, "position": position, "total": session.total, "kind": q.origin,
        "written_with_ai": q.created_with == "AI", "paper_year": row.year, "topic": row.topic,
        "difficulty": v.difficulty, "passage": v.passage, "stem": v.stem,
        "options": [{"label": "ABCDE"[i], "text": getattr(v, f"option_{stored.lower()}")}
                    for i, stored in enumerate(item.option_order)],
        "chosen_option": _shown(item, item.chosen_option), "bookmarked": row.bookmarked,
        "attribution": row.attribution, "result": _result(session, item, v),
    }


async def answer(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID, position: int, option: str) -> dict[str, Any]:
    """The session lock puts simultaneous answers in order: the first one counts."""
    session = await _load(db, session_id, user_id, lock=True)
    row = await _item(db, session, position)
    item, version = row.PracticeItem, row.QuestionVersion
    index = "ABCDE".index(option)
    if index >= len(item.option_order):
        raise Conflict("This question has no such option.", code="OPTION_INVALID")
    stored = item.option_order[index]
    repeat = item.chosen_option == stored
    if not repeat:
        if session.status != "ACTIVE":
            raise Conflict("This session is finished.", code="SESSION_FINISHED")
        if session.mode == "LEARNING" and item.chosen_option is not None:
            raise Conflict("You have already answered this question.", code="ALREADY_ANSWERED")
        item.chosen_option, item.is_correct, item.answered_at = stored, stored == version.correct_option, utcnow()
        await db.flush()
        if session.mode == "LEARNING" and not await repo.anything_left(db, session.id):
            await _complete(db, session)
        await db.commit()
    return {"chosen_option": option, "session_completed": session.status == "COMPLETED",
            "result": _result(session, item, version)}


# ------------------------------------------------------------------------------- bookmarks and progress
async def _served(db: AsyncSession, user_id: uuid.UUID, question_id: uuid.UUID) -> Any:
    row = await repo.served_question(db, user_id, question_id)
    if row is None:
        raise NotFound("Question not found.")
    return row


async def add_bookmark(db: AsyncSession, user_id: uuid.UUID, question_id: uuid.UUID) -> None:
    await _require_access(db, user_id, (await _served(db, user_id, question_id)).examination_id)
    await db.execute(insert(PracticeBookmark).values(user_id=user_id, question_id=question_id, created_at=utcnow())
                     .on_conflict_do_nothing())
    await db.commit()


async def remove_bookmark(db: AsyncSession, user_id: uuid.UUID, question_id: uuid.UUID) -> None:
    await db.execute(delete(PracticeBookmark).where(PracticeBookmark.user_id == user_id,
                                                    PracticeBookmark.question_id == question_id))
    await db.commit()


async def list_bookmarks(db: AsyncSession, user_id: uuid.UUID, examination_id: uuid.UUID, subject_id: uuid.UUID,
                         params: Any) -> dict[str, Any]:
    await _require_access(db, user_id, examination_id)
    total, items = await repo.bookmarks(db, user_id, examination_id, subject_id, params.page_size, params.offset)
    return {"items": items, "page": params.page, "page_size": params.page_size, "total": total}


async def close_overdue(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Mocks left open past their time are marked before any history or progress is shown."""
    overdue = (await db.scalars(select(PracticeSession.id).where(
        PracticeSession.user_id == user_id, PracticeSession.status == "ACTIVE",
        PracticeSession.deadline_at <= utcnow()))).all()
    for session_id in overdue:
        await _load(db, session_id, user_id, lock=True)


# ------------------------------------------------------------------------------- reports
async def report(db: AsyncSession, user_id: uuid.UUID, question_id: uuid.UUID, data: ReportIn) -> QuestionReport:
    served = await _served(db, user_id, question_id)
    record = QuestionReport(id=uuid.uuid4(), question_id=question_id, version_id=served.version_id, user_id=user_id,
                            **data.model_dump())
    db.add(record)
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise Conflict("You have already reported this question. We are looking into it.", code="ALREADY_REPORTED") from exc
    return record


async def resolve_report(db: AsyncSession, report_id: uuid.UUID, data: ResolveIn, actor_id: uuid.UUID) -> QuestionReport:
    """Upholding a report does not withdraw the question by itself; staff withdraw or correct it in the question bank."""
    record = await db.get(QuestionReport, report_id, with_for_update=True)
    if record is None:
        raise NotFound("Report not found.")
    if record.status != "OPEN":
        raise Conflict("This report has already been dealt with.")
    record.status, record.resolution_note = data.status, data.note
    record.resolved_by, record.resolved_at = actor_id, utcnow()
    audit.record(db, action="practice.report_resolved", actor_id=actor_id, resource_type="question_report",
                 resource_id=record.id, details={"question_id": str(record.question_id), "status": data.status})
    await db.commit()
    return record


# ------------------------------------------------------------------------------- personal data
async def export_for(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """The candidate's own history. Question wording and answers are not their data and are left out."""
    sessions = (await db.scalars(select(PracticeSession).where(PracticeSession.user_id == user_id)
                                 .order_by(PracticeSession.created_at))).all()
    answers = (await db.execute(
        select(PracticeItem.session_id, PracticeItem.position, PracticeItem.question_id, PracticeItem.answered_at,
               PracticeItem.is_correct).join(PracticeSession, PracticeSession.id == PracticeItem.session_id)
        .where(PracticeSession.user_id == user_id, repo.counted()).order_by(PracticeItem.answered_at))).mappings().all()
    marked = (await db.scalars(select(PracticeBookmark).where(PracticeBookmark.user_id == user_id))).all()
    reports = (await db.scalars(select(QuestionReport).where(QuestionReport.user_id == user_id))).all()

    def rows(items: Any, *cols: str) -> list[dict[str, str | None]]:
        return [{c: None if getattr(r, c) is None else str(getattr(r, c)) for c in cols} for r in items]

    return {"sessions": rows(sessions, "id", "examination_id", "subject_id", "mode", "status", "total", "score",
                             "answered", "created_at", "finished_at"),
            "answers": [{k: str(v) for k, v in a.items()} for a in answers],
            "bookmarks": rows(marked, "question_id", "created_at"),
            "question_reports": rows(reports, "question_id", "reason", "details", "status", "created_at")}


async def erase_user(db: AsyncSession, user_id: uuid.UUID) -> int:
    """Account erasure: practice history goes; reports stay without the person or their words. Caller commits."""
    await db.execute(delete(PracticeBookmark).where(PracticeBookmark.user_id == user_id))
    await db.execute(update(QuestionReport).where(QuestionReport.user_id == user_id).values(user_id=None, details=None))
    gone = await db.execute(delete(PracticeSession).where(PracticeSession.user_id == user_id)
                            .returning(PracticeSession.id))
    return len(gone.all())
