"""Practice queries."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import ColumnElement, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utcnow
from app.modules.academic.models import Examination, ExaminationBody, ExaminationSubject, Subject, Topic
from app.modules.practice.models import PracticeBookmark, PracticeItem, PracticeSession
from app.modules.practice.schemas import SessionIn
from app.modules.question_bank.models import ExamPaper, Question, QuestionSource, QuestionVersion
from app.modules.question_generation.models import PracticeSetting


def showable() -> ColumnElement[bool]:
    """Published, and we still have the right to show it. Needs Question joined to QuestionSource."""
    return and_(Question.status == "PUBLISHED", QuestionSource.status == "APPROVED",
                or_(QuestionSource.valid_until.is_(None), QuestionSource.valid_until > utcnow()))


def counted() -> ColumnElement[bool]:
    """Answers that count towards progress. A mock's answers count, and are revealed, only when it is finished."""
    return and_(PracticeItem.chosen_option.is_not(None),
                or_(PracticeSession.mode == "LEARNING", PracticeSession.status == "COMPLETED"))


async def subjects(db: AsyncSession) -> Sequence[Any]:
    available = (select(Question.examination_id, Question.subject_id, func.count().label("n"))
                 .join(QuestionSource, QuestionSource.id == Question.source_id).where(showable())
                 .group_by(Question.examination_id, Question.subject_id).subquery())
    es = ExaminationSubject
    stmt = (
        select(Examination.id.label("examination_id"), Examination.code, ExaminationBody.code.label("body"),
               Examination.name.label("exam_name"), Subject.id.label("subject_id"),
               func.coalesce(es.display_name, Subject.name).label("name"), PracticeSetting.session_size,
               PracticeSetting.mock_seconds_per_question,
               func.coalesce(available.c.n, 0).label("available"))
        .select_from(es)
        .join(Examination, Examination.id == es.examination_id)
        .join(ExaminationBody, ExaminationBody.id == Examination.body_id)
        .join(Subject, Subject.id == es.subject_id)
        .join(PracticeSetting, (PracticeSetting.examination_id == es.examination_id)
              & (PracticeSetting.subject_id == es.subject_id))
        .outerjoin(available, (available.c.examination_id == es.examination_id)
                   & (available.c.subject_id == es.subject_id))
        .where(*(m.status == "ACTIVE" for m in (es, Examination, ExaminationBody, Subject)))
        .order_by(ExaminationBody.code, Examination.name, Subject.name)
    )
    return (await db.execute(stmt)).mappings().all()


async def topic_choices(db: AsyncSession, examination_id: uuid.UUID, subject_id: uuid.UUID) -> Sequence[Any]:
    return (await db.execute(
        select(Topic.id.label("topic_id"), Topic.name, func.count().label("available"))
        .join(Question, Question.topic_id == Topic.id).join(QuestionSource, QuestionSource.id == Question.source_id)
        .where(Question.examination_id == examination_id, Question.subject_id == subject_id, showable())
        .group_by(Topic.id, Topic.name).order_by(Topic.name))).mappings().all()


async def paper_choices(db: AsyncSession, examination_id: uuid.UUID, subject_id: uuid.UUID) -> Sequence[Any]:
    return (await db.execute(
        select(ExamPaper.id.label("paper_id"), ExamPaper.year, ExamPaper.sitting, func.count().label("available"))
        .join(Question, Question.paper_id == ExamPaper.id)
        .join(QuestionSource, QuestionSource.id == Question.source_id)
        .where(ExamPaper.examination_id == examination_id, ExamPaper.subject_id == subject_id,
               ExamPaper.status == "ACTIVE", showable())
        .group_by(ExamPaper.id).order_by(ExamPaper.year.desc(), ExamPaper.sitting))).mappings().all()


async def pick(db: AsyncSession, user_id: uuid.UUID, data: SessionIn, limit: int) -> Sequence[Any]:
    """The session's questions: ones this candidate has not seen come first, spread evenly over the topics."""
    base = (select(Question.id, Question.published_version_id, Question.origin, Question.paper_number, Question.topic_id)
            .join(QuestionSource, QuestionSource.id == Question.source_id)
            .where(Question.examination_id == data.examination_id, Question.subject_id == data.subject_id, showable()))
    if data.paper_id:
        stmt = base.join(ExamPaper, ExamPaper.id == Question.paper_id).where(
            ExamPaper.id == data.paper_id, ExamPaper.status == "ACTIVE")
        return (await db.execute(stmt.order_by(Question.paper_number).limit(200))).all()
    if data.topic_ids:
        base = base.where(Question.topic_id.in_(data.topic_ids))
    if data.difficulty:
        base = base.join(QuestionVersion, QuestionVersion.id == Question.published_version_id).where(
            QuestionVersion.difficulty == data.difficulty)
    if data.choose_from == "BOOKMARKED":
        base = base.where(select(PracticeBookmark.user_id).where(
            PracticeBookmark.user_id == user_id, PracticeBookmark.question_id == Question.id).exists())
    if data.choose_from == "INCORRECT":
        latest = (select(PracticeItem.question_id, PracticeItem.is_correct)
                  .join(PracticeSession, PracticeSession.id == PracticeItem.session_id)
                  .where(PracticeSession.user_id == user_id, PracticeSession.examination_id == data.examination_id,
                         PracticeSession.subject_id == data.subject_id, counted())
                  .distinct(PracticeItem.question_id)
                  .order_by(PracticeItem.question_id, PracticeItem.answered_at.desc()).subquery())
        base = base.join(latest, latest.c.question_id == Question.id).where(latest.c.is_correct.is_(False))
    seen = (select(PracticeItem.question_id, func.count().label("times"))
            .join(PracticeSession, PracticeSession.id == PracticeItem.session_id)
            .where(PracticeSession.user_id == user_id, PracticeSession.examination_id == data.examination_id,
                   PracticeSession.subject_id == data.subject_id)
            .group_by(PracticeItem.question_id).subquery())
    times = func.coalesce(seen.c.times, 0)
    ranked = (base.add_columns(
        times.label("times"),
        func.row_number().over(partition_by=(Question.topic_id, times), order_by=func.random()).label("turn"))
        .outerjoin(seen, seen.c.question_id == Question.id).subquery())
    chosen = (select(ranked).order_by(ranked.c.times, ranked.c.turn, func.random()).limit(limit).subquery())
    return (await db.execute(select(chosen).order_by(func.random()))).all()


async def served_since(db: AsyncSession, user_id: uuid.UUID, since: Any) -> int:
    return int(await db.scalar(select(func.coalesce(func.sum(PracticeSession.total), 0)).where(
        PracticeSession.user_id == user_id, PracticeSession.created_at >= since)) or 0)


async def get_session(db: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID, *, lock: bool) -> PracticeSession | None:
    stmt = select(PracticeSession).where(PracticeSession.id == session_id, PracticeSession.user_id == user_id)
    return await db.scalar((stmt.with_for_update() if lock else stmt).execution_options(populate_existing=True))


async def item_states(db: AsyncSession, session_id: uuid.UUID) -> Sequence[Any]:
    return (await db.execute(
        select(PracticeItem.position, PracticeItem.chosen_option, PracticeItem.is_correct, showable().label("showable"))
        .join(Question, Question.id == PracticeItem.question_id)
        .join(QuestionSource, QuestionSource.id == Question.source_id)
        .where(PracticeItem.session_id == session_id).order_by(PracticeItem.position))).all()


async def anything_left(db: AsyncSession, session_id: uuid.UUID) -> bool:
    return bool(await db.scalar(select(
        select(PracticeItem.position).join(Question, Question.id == PracticeItem.question_id)
        .join(QuestionSource, QuestionSource.id == Question.source_id)
        .where(PracticeItem.session_id == session_id, PracticeItem.chosen_option.is_(None), showable()).exists())))


async def get_item(db: AsyncSession, session: PracticeSession, position: int) -> Any | None:
    marked = select(PracticeBookmark.user_id).where(
        PracticeBookmark.user_id == session.user_id, PracticeBookmark.question_id == PracticeItem.question_id).exists()
    return (await db.execute(
        select(PracticeItem, Question, QuestionVersion, QuestionSource.attribution, Topic.name.label("topic"),
               ExamPaper.year, marked.label("bookmarked"), showable().label("showable"))
        .join(Question, Question.id == PracticeItem.question_id)
        .join(QuestionVersion, QuestionVersion.id == PracticeItem.version_id)
        .join(QuestionSource, QuestionSource.id == Question.source_id)
        .join(Topic, Topic.id == Question.topic_id)
        .outerjoin(ExamPaper, ExamPaper.id == Question.paper_id)
        .where(PracticeItem.session_id == session.id, PracticeItem.position == position)
        .execution_options(populate_existing=True))).one_or_none()


async def served_question(db: AsyncSession, user_id: uuid.UUID, question_id: uuid.UUID) -> Any | None:
    """The latest version of a question this candidate was given, or None: they can act only on those."""
    return (await db.execute(
        select(PracticeItem.version_id, PracticeSession.examination_id)
        .join(PracticeSession, PracticeSession.id == PracticeItem.session_id)
        .where(PracticeSession.user_id == user_id, PracticeItem.question_id == question_id)
        .order_by(PracticeSession.created_at.desc()).limit(1))).one_or_none()


async def bookmarks(db: AsyncSession, user_id: uuid.UUID, examination_id: uuid.UUID, subject_id: uuid.UUID,
                    limit: int, offset: int) -> tuple[int, Sequence[Any]]:
    stmt = (select(Question.id.label("question_id"), Topic.name.label("topic"), QuestionVersion.stem,
                   PracticeBookmark.created_at)
            .join(Question, Question.id == PracticeBookmark.question_id)
            .join(QuestionVersion, QuestionVersion.id == Question.published_version_id)
            .join(QuestionSource, QuestionSource.id == Question.source_id).join(Topic, Topic.id == Question.topic_id)
            .where(PracticeBookmark.user_id == user_id, Question.examination_id == examination_id,
                   Question.subject_id == subject_id, showable()))
    total = await db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = await db.execute(stmt.order_by(PracticeBookmark.created_at.desc(), Question.id).limit(limit).offset(offset))
    return total, rows.mappings().all()


async def progress(db: AsyncSession, user_id: uuid.UUID, examination_id: uuid.UUID,
                   subject_id: uuid.UUID | None) -> list[dict[str, Any]]:
    """By subject, or by topic within one subject."""
    group = (Topic.id, Topic.name) if subject_id else (
        Subject.id, func.coalesce(ExaminationSubject.display_name, Subject.name))
    stmt = (
        select(group[0].label("id"), group[1].label("name"), func.count().label("answered"),
               func.count().filter(PracticeItem.is_correct).label("correct"),
               func.max(PracticeItem.answered_at).label("last_answered_at"))
        .select_from(PracticeItem)
        .join(PracticeSession, PracticeSession.id == PracticeItem.session_id)
        .where(PracticeSession.user_id == user_id, PracticeSession.examination_id == examination_id, counted())
        .group_by(*group).order_by(group[1])
    )
    if subject_id:
        stmt = (stmt.join(Question, Question.id == PracticeItem.question_id).join(Topic, Topic.id == Question.topic_id)
                .where(PracticeSession.subject_id == subject_id))
    else:
        stmt = stmt.join(Subject, Subject.id == PracticeSession.subject_id).join(
            ExaminationSubject, (ExaminationSubject.examination_id == PracticeSession.examination_id)
            & (ExaminationSubject.subject_id == PracticeSession.subject_id))
    return [{**r, "percent": round(100 * r["correct"] / r["answered"])} for r in (await db.execute(stmt)).mappings()]
