from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import Select, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.academic.models import (
    Examination,
    ExaminationBody,
    ExaminationSubject,
    Subject,
    Subtopic,
    Topic,
)
from app.modules.question_bank.models import (
    ExamPaper,
    Question,
    QuestionSource,
    QuestionValidation,
    QuestionVersion,
)


async def exam_subject_active(db: AsyncSession, examination_id: uuid.UUID, subject_id: uuid.UUID) -> bool:
    stmt = (
        select(ExaminationSubject.subject_id)
        .join(Examination, Examination.id == ExaminationSubject.examination_id)
        .join(ExaminationBody, ExaminationBody.id == Examination.body_id)
        .join(Subject, Subject.id == ExaminationSubject.subject_id)
        .where(
            ExaminationSubject.examination_id == examination_id,
            ExaminationSubject.subject_id == subject_id,
            *(m.status == "ACTIVE" for m in (ExaminationSubject, Examination, ExaminationBody, Subject)),
        )
    )
    return await db.scalar(stmt) is not None


async def topic_active(
    db: AsyncSession, subject_id: uuid.UUID, topic_id: uuid.UUID, subtopic_id: uuid.UUID | None
) -> bool:
    stmt = select(Topic.id).where(Topic.id == topic_id, Topic.subject_id == subject_id, Topic.status == "ACTIVE")
    if subtopic_id is not None:
        stmt = stmt.where(
            exists().where(Subtopic.id == subtopic_id, Subtopic.topic_id == Topic.id, Subtopic.status == "ACTIVE")
        )
    return await db.scalar(stmt) is not None


async def get_paper(db: AsyncSession, paper_id: uuid.UUID, *, lock: bool = False) -> ExamPaper | None:
    return await db.get(ExamPaper, paper_id, with_for_update=lock or None, populate_existing=lock)


async def get_source(
    db: AsyncSession, source_id: uuid.UUID, *, lock: bool = False, share: bool = False
) -> QuestionSource | None:
    mode = {"read": True} if share else (lock or None)
    return await db.get(QuestionSource, source_id, with_for_update=mode, populate_existing=lock or share)


async def get_question(db: AsyncSession, question_id: uuid.UUID, *, lock: bool = False) -> Question | None:
    return await db.get(Question, question_id, with_for_update=lock or None, populate_existing=lock)


async def versions(db: AsyncSession, question_id: uuid.UUID) -> Sequence[QuestionVersion]:
    stmt = select(QuestionVersion).where(QuestionVersion.question_id == question_id)
    return (await db.scalars(stmt.order_by(QuestionVersion.number.desc()))).all()


async def latest_version(db: AsyncSession, question_id: uuid.UUID) -> QuestionVersion:
    stmt = select(QuestionVersion).where(QuestionVersion.question_id == question_id)
    return (await db.scalars(stmt.order_by(QuestionVersion.number.desc()).limit(1))).one()


async def validations(db: AsyncSession, question_id: uuid.UUID) -> Sequence[QuestionValidation]:
    stmt = (
        select(QuestionValidation)
        .join(QuestionVersion, QuestionVersion.id == QuestionValidation.version_id)
        .where(QuestionVersion.question_id == question_id)
        .order_by(QuestionValidation.created_at.desc(), QuestionValidation.id)
    )
    return (await db.scalars(stmt)).all()


async def latest_validation(db: AsyncSession, version_id: uuid.UUID) -> QuestionValidation | None:
    stmt = select(QuestionValidation).where(QuestionValidation.version_id == version_id)
    return await db.scalar(stmt.order_by(QuestionValidation.created_at.desc(), QuestionValidation.id).limit(1))


async def published_duplicate(db: AsyncSession, question: Question, fingerprint: str) -> bool:
    stmt = select(Question.id).where(
        Question.examination_id == question.examination_id,
        Question.subject_id == question.subject_id,
        Question.published_fingerprint == fingerprint,
        Question.id != question.id,
    )
    return await db.scalar(stmt.limit(1)) is not None


async def withdraw_questions_of(db: AsyncSession, source_id: uuid.UUID) -> list[uuid.UUID]:
    stmt = (
        update(Question)
        .where(Question.source_id == source_id, Question.status == "PUBLISHED")
        .values(
            status="WITHDRAWN",
            published_version_id=None,
            published_validation_id=None,
            published_passed=None,
            published_fingerprint=None,
        )
        .returning(Question.id)
        .execution_options(synchronize_session=False)
    )
    return list((await db.scalars(stmt)).all())


def papers(examination_id: uuid.UUID | None, subject_id: uuid.UUID | None, year: int | None) -> Select:
    stmt = select(ExamPaper)
    for column, value in (
        (ExamPaper.examination_id, examination_id),
        (ExamPaper.subject_id, subject_id),
        (ExamPaper.year, year),
    ):
        if value is not None:
            stmt = stmt.where(column == value)
    return stmt.order_by(ExamPaper.year.desc(), ExamPaper.sitting, ExamPaper.id)


def sources(status: str | None) -> Select:
    stmt = select(QuestionSource)
    if status is not None:
        stmt = stmt.where(QuestionSource.status == status)
    return stmt.order_by(QuestionSource.created_at.desc(), QuestionSource.id)


def questions(**filters: object) -> Select:
    stmt = select(Question)
    for name, value in filters.items():
        if value is not None:
            stmt = stmt.where(getattr(Question, name) == value)
    return stmt.order_by(Question.created_at.desc(), Question.id)
