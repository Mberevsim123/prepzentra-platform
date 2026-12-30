"""Staff controls and coverage figures for question generation."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, Forbidden, NotFound
from app.core.time import utcnow
from app.modules.academic.models import Examination, ExaminationBody, ExaminationSubject, Subject, Topic
from app.modules.audit import service as audit
from app.modules.question_bank.models import ORIGINAL_WORK, Question, QuestionSource
from app.modules.question_bank.repository import exam_subject_active
from app.modules.question_generation.models import ExamTopic, PracticeSetting, QuestionJob, SyllabusReference
from app.modules.question_generation.schemas import ReferenceIn, SettingIn, TopicPatch

SOURCE_TITLE = "PrepZentra AI practice questions"


async def original_source(db: AsyncSession) -> QuestionSource:
    """The source every AI question is filed under. Withdrawing it takes them all down and stops generation."""
    source = await db.scalar(select(QuestionSource).where(
        QuestionSource.title == SOURCE_TITLE, QuestionSource.licence == ORIGINAL_WORK,
        QuestionSource.status == "APPROVED").order_by(QuestionSource.created_at).limit(1))
    if source is None:
        raise Conflict("The source for AI questions is not approved. Switch generation on again to create it.",
                       code="SOURCE_NOT_APPROVED")
    return source


async def save_setting(db: AsyncSession, examination_id: uuid.UUID, subject_id: uuid.UUID, data: SettingIn,
                       actor_id: uuid.UUID, *, is_owner: bool) -> PracticeSetting:
    """Super admin only: switching generation on spends money and lets checked questions publish by themselves."""
    if not is_owner:
        raise Forbidden("Only the super admin can change question generation.")
    if not await exam_subject_active(db, examination_id, subject_id):
        raise NotFound("The subject is not active for this examination.")
    setting = await db.get(PracticeSetting, (examination_id, subject_id), with_for_update=True)
    if setting is None:
        setting = PracticeSetting(examination_id=examination_id, subject_id=subject_id)
        db.add(setting)
    for key, value in data.model_dump(exclude_none=True).items():
        setattr(setting, key, value)
    setting.updated_by = actor_id
    if data.auto_generate:
        await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(SOURCE_TITLE))))
        try:
            await original_source(db)
        except Conflict:
            db.add(QuestionSource(title=SOURCE_TITLE, rights_holder="PrepZentra", licence=ORIGINAL_WORK,
                                  status="APPROVED", created_by=actor_id, reviewed_by=actor_id, reviewed_at=utcnow(),
                                  owner_approved=True))
    audit.record(db, action="question_generation.setting_changed", actor_id=actor_id, resource_type="exam_subject",
                 resource_id=subject_id, details={"examination_id": str(examination_id), **data.model_dump(exclude_none=True)})
    await db.commit()
    return setting


async def add_reference(db: AsyncSession, data: ReferenceIn, actor_id: uuid.UUID) -> SyllabusReference:
    if not await exam_subject_active(db, data.examination_id, data.subject_id):
        raise Conflict("The subject is not active for this examination.", code="EXAM_SUBJECT_INACTIVE")
    reference = SyllabusReference(id=uuid.uuid4(), **data.model_dump(exclude={"text"}), content=data.text,
                                  created_by=actor_id)
    db.add(reference)
    await db.flush()
    db.add(QuestionJob(kind="RESEARCH", examination_id=data.examination_id, subject_id=data.subject_id,
                       reference_id=reference.id))
    audit.record(db, action="question_generation.reference_added", actor_id=actor_id,
                 resource_type="syllabus_reference", resource_id=reference.id, details={"url": data.url})
    await db.commit()
    return reference


async def change_topic(db: AsyncSession, examination_id: uuid.UUID, topic_id: uuid.UUID, data: TopicPatch,
                       actor_id: uuid.UUID) -> None:
    row = await db.get(ExamTopic, (examination_id, topic_id), with_for_update=True)
    if row is None:
        raise NotFound("Topic not found for this examination.")
    changes = data.model_dump(exclude_none=True)
    for key, value in changes.items():
        setattr(row, key, value)
    audit.record(db, action="question_generation.topic_changed", actor_id=actor_id, resource_type="exam_topic",
                 resource_id=topic_id, details={"examination_id": str(examination_id), "fields": sorted(changes)})
    await db.commit()


# ------------------------------------------------------------------------------- coverage
async def coverage(db: AsyncSession, *, body: str | None = None) -> list[dict[str, Any]]:
    """One row per exam subject; subjects with the least of what they need come first."""
    published = (select(Question.examination_id, Question.subject_id, func.count().label("n"))
                 .where(Question.status == "PUBLISHED").group_by(Question.examination_id, Question.subject_id).subquery())
    topics = (select(ExamTopic.examination_id, ExamTopic.subject_id, func.count().label("n"))
              .where(ExamTopic.status == "ACTIVE").group_by(ExamTopic.examination_id, ExamTopic.subject_id).subquery())
    s = PracticeSetting
    stmt = (
        select(s.examination_id, s.subject_id, ExaminationBody.code.label("body"),
               func.coalesce(ExaminationSubject.display_name, Subject.name).label("subject"),
               func.coalesce(topics.c.n, 0).label("topics"), func.coalesce(published.c.n, 0).label("published"),
               s.session_size, s.bank_target, s.mock_seconds_per_question, s.auto_generate)
        .join(ExaminationSubject, (ExaminationSubject.examination_id == s.examination_id)
              & (ExaminationSubject.subject_id == s.subject_id))
        .join(Examination, Examination.id == s.examination_id)
        .join(ExaminationBody, ExaminationBody.id == Examination.body_id)
        .join(Subject, Subject.id == s.subject_id)
        .outerjoin(published, (published.c.examination_id == s.examination_id)
                   & (published.c.subject_id == s.subject_id))
        .outerjoin(topics, (topics.c.examination_id == s.examination_id) & (topics.c.subject_id == s.subject_id))
        .where(ExaminationSubject.status == "ACTIVE")
        .order_by(func.coalesce(published.c.n, 0) * 1.0 / s.bank_target, ExaminationBody.code, Subject.name)
    )
    if body:
        stmt = stmt.where(ExaminationBody.code == body)
    return [{**r, "ready": r["published"] >= r["session_size"]} for r in (await db.execute(stmt)).mappings()]


@dataclass(frozen=True)
class TopicCount:
    examination_id: uuid.UUID
    subject_id: uuid.UUID
    topic_id: uuid.UUID
    name: str
    outline: str
    status: str
    published: int
    target: int
    auto_generate: bool

    @property
    def missing(self) -> int:
        return max(0, self.target - self.published)


async def topic_counts(db: AsyncSession, *, examination_id: uuid.UUID | None = None,
                       subject_id: uuid.UUID | None = None) -> list[TopicCount]:
    """The subject's target is shared equally between its active topics."""
    s, t = PracticeSetting, ExamTopic
    published = (select(Question.examination_id, Question.topic_id, func.count().label("n"))
                 .where(Question.status == "PUBLISHED").group_by(Question.examination_id, Question.topic_id).subquery())
    active = (select(t.examination_id, t.subject_id, func.count().label("n")).where(t.status == "ACTIVE")
              .group_by(t.examination_id, t.subject_id).subquery())
    stmt = (
        select(t.examination_id, t.subject_id, t.topic_id, Topic.name, t.outline, t.status,
               func.coalesce(published.c.n, 0), s.bank_target, func.coalesce(active.c.n, 1), s.auto_generate)
        .join(s, (s.examination_id == t.examination_id) & (s.subject_id == t.subject_id))
        .join(Topic, Topic.id == t.topic_id)
        .outerjoin(published, (published.c.examination_id == t.examination_id) & (published.c.topic_id == t.topic_id))
        .outerjoin(active, (active.c.examination_id == t.examination_id) & (active.c.subject_id == t.subject_id))
        .order_by(Topic.name)
    )
    if examination_id:
        stmt = stmt.where(t.examination_id == examination_id)
    if subject_id:
        stmt = stmt.where(t.subject_id == subject_id)
    return [TopicCount(*r[:7], target=-(-r[7] // r[8]) if r[5] == "ACTIVE" else 0, auto_generate=r[9])
            for r in (await db.execute(stmt)).all()]


async def topic_shortfalls(db: AsyncSession) -> list[TopicCount]:
    """Topics that need questions, in subjects that are switched on and active; the emptiest first."""
    active = {(r[0], r[1]) for r in (await db.execute(
        select(ExaminationSubject.examination_id, ExaminationSubject.subject_id)
        .join(Examination, Examination.id == ExaminationSubject.examination_id)
        .join(Subject, Subject.id == ExaminationSubject.subject_id)
        .where(ExaminationSubject.status == "ACTIVE", Examination.status == "ACTIVE", Subject.status == "ACTIVE"))).all()}
    rows = [r for r in await topic_counts(db)
            if r.auto_generate and r.status == "ACTIVE" and r.missing and (r.examination_id, r.subject_id) in active]
    return sorted(rows, key=lambda r: r.published / r.target)
