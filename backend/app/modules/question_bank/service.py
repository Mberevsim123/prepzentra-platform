"""Question bank rules.

A question is published only when its newest version has passed an answer check made by someone other than its author,
and its source is approved and in date. The super admin may do each step on their own work, but no step is skipped.
AI questions follow the same rules: another AI provider checks them, then `publish` runs with no staff actor.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
import uuid

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound
from app.core.time import utcnow
from app.modules.audit import service as audit
from app.modules.question_bank import repository as repo
from app.modules.question_bank.models import (
    ORIGINAL_WORK,
    ExamPaper,
    Question,
    QuestionSource,
    QuestionValidation,
    QuestionVersion,
)
from app.modules.question_bank.schemas import PaperIn, QuestionIn, SourceIn, ValidationIn, VersionIn


def _clean(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def fingerprint(content: VersionIn) -> str:
    """Same wording and options give the same value, whatever the spacing, stem capitals or option order.
    Option capitals are kept: in genetics, "Tt" and "tt" are different answers."""
    parts = [_clean(content.passage or "").casefold(), _clean(content.stem).casefold()]
    parts.append(sorted(_clean(o) for o in content.options()))
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


async def _commit(db: AsyncSession, message: str, code: str) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise Conflict(message, code=code) from exc


async def _require_exam_subject(db: AsyncSession, examination_id: uuid.UUID, subject_id: uuid.UUID) -> None:
    if not await repo.exam_subject_active(db, examination_id, subject_id):
        raise Conflict("The subject is not active for this examination.", code="EXAM_SUBJECT_INACTIVE")


async def _require_topic(
    db: AsyncSession, subject_id: uuid.UUID, topic_id: uuid.UUID, subtopic_id: uuid.UUID | None
) -> None:
    if not await repo.topic_active(db, subject_id, topic_id, subtopic_id):
        raise Conflict("The topic or subtopic is not active for this subject.", code="TOPIC_INACTIVE")


# --------------------------------------------------------------------------- papers
async def create_paper(db: AsyncSession, data: PaperIn, actor_id: uuid.UUID) -> ExamPaper:
    if data.year > utcnow().year:
        raise BadRequest("A past paper cannot be from a future year.", code="PAPER_YEAR_INVALID")
    await _require_exam_subject(db, data.examination_id, data.subject_id)
    paper = ExamPaper(id=uuid.uuid4(), **data.model_dump(), created_by=actor_id)
    db.add(paper)
    audit.record(db, action="question_bank.paper.created", actor_id=actor_id, resource_type="exam_paper",
                 resource_id=paper.id)
    await _commit(db, "That paper already exists.", "PAPER_EXISTS")
    return paper


async def set_paper_status(db: AsyncSession, paper_id: uuid.UUID, status: str, actor_id: uuid.UUID) -> ExamPaper:
    paper = await repo.get_paper(db, paper_id, lock=True)
    if paper is None:
        raise NotFound("Paper not found.")
    paper.status = status
    audit.record(db, action="question_bank.paper.status_changed", actor_id=actor_id, resource_type="exam_paper",
                 resource_id=paper.id, details={"status": status})
    await db.commit()
    return paper


# --------------------------------------------------------------------------- sources
def _expired(source: QuestionSource) -> bool:
    return source.valid_until is not None and source.valid_until <= utcnow()


async def create_source(db: AsyncSession, data: SourceIn, actor_id: uuid.UUID) -> QuestionSource:
    source = QuestionSource(id=uuid.uuid4(), **data.model_dump(), created_by=actor_id)
    db.add(source)
    audit.record(db, action="question_bank.source.created", actor_id=actor_id, resource_type="question_source",
                 resource_id=source.id, details={"licence": source.licence})
    await db.commit()
    return source


async def approve_source(
    db: AsyncSession, source_id: uuid.UUID, actor_id: uuid.UUID, *, is_owner: bool
) -> QuestionSource:
    source = await repo.get_source(db, source_id, lock=True)
    if source is None:
        raise NotFound("Source not found.")
    if source.status != "DRAFT":
        raise Conflict("Only a draft source can be approved.")
    own = source.created_by == actor_id
    if own and not is_owner:
        raise Forbidden("A different staff member must approve this source.")
    if _expired(source):
        raise Conflict("This permission has expired.", code="SOURCE_EXPIRED")
    source.status, source.reviewed_by, source.reviewed_at, source.owner_approved = "APPROVED", actor_id, utcnow(), own
    audit.record(db, action="question_bank.source.approved", actor_id=actor_id, resource_type="question_source",
                 resource_id=source.id, details={"owner_approved": True} if own else None)
    await db.commit()
    return source


async def withdraw_source(db: AsyncSession, source_id: uuid.UUID, reason: str, actor_id: uuid.UUID) -> QuestionSource:
    """Losing the right to use a source takes every question from it down in the same transaction."""
    source = await repo.get_source(db, source_id, lock=True)
    if source is None:
        raise NotFound("Source not found.")
    if source.status != "APPROVED":
        raise Conflict("Only an approved source can be withdrawn.")
    source.status = "WITHDRAWN"
    taken_down = await repo.withdraw_questions_of(db, source.id)
    audit.record(db, action="question_bank.source.withdrawn", actor_id=actor_id, resource_type="question_source",
                 resource_id=source.id, details={"reason": reason, "questions_withdrawn": len(taken_down)})
    await db.commit()
    return source


# --------------------------------------------------------------------------- questions
def _new_version(question_id: uuid.UUID, number: int, content: VersionIn, actor_id: uuid.UUID) -> QuestionVersion:
    return QuestionVersion(question_id=question_id, number=number, **content.model_dump(),
                           fingerprint=fingerprint(content), created_by=actor_id)


async def _locked_question(db: AsyncSession, question_id: uuid.UUID) -> Question:
    question = await repo.get_question(db, question_id, lock=True)
    if question is None:
        raise NotFound("Question not found.")
    return question


async def create_question(db: AsyncSession, data: QuestionIn, actor_id: uuid.UUID) -> Question:
    await _require_exam_subject(db, data.examination_id, data.subject_id)
    await _require_topic(db, data.subject_id, data.topic_id, data.subtopic_id)
    source = await repo.get_source(db, data.source_id)
    if source is None:
        raise NotFound("Source not found.")
    if source.status == "WITHDRAWN":
        raise Conflict("This source has been withdrawn.", code="SOURCE_NOT_APPROVED")
    if data.origin == "PAST":
        if source.licence == ORIGINAL_WORK:
            raise Conflict("Original work cannot be recorded as a past question.", code="PAST_SOURCE_INVALID")
        paper = await repo.get_paper(db, data.paper_id)
        if (
            paper is None
            or paper.status != "ACTIVE"
            or (paper.examination_id, paper.subject_id) != (data.examination_id, data.subject_id)
        ):
            raise Conflict("The paper is not active for this examination and subject.", code="PAPER_INVALID")
    question = Question(id=uuid.uuid4(), **data.model_dump(exclude={"content"}), created_with="HUMAN",
                        created_by=actor_id)
    db.add(question)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise Conflict("That question number is already recorded for this paper.", code="PAPER_NUMBER_TAKEN") from exc
    db.add(_new_version(question.id, 1, data.content, actor_id))
    audit.record(db, action="question_bank.question.created", actor_id=actor_id, resource_type="question",
                 resource_id=question.id, details={"origin": question.origin})
    await db.commit()
    return question


async def detail(db: AsyncSession, question_id: uuid.UUID) -> dict:
    question = await repo.get_question(db, question_id)
    if question is None:
        raise NotFound("Question not found.")
    columns = {c.key: getattr(question, c.key) for c in Question.__table__.columns}
    return {**columns, "versions": await repo.versions(db, question_id),
            "validations": await repo.validations(db, question_id)}


async def add_version(db: AsyncSession, question_id: uuid.UUID, content: VersionIn, actor_id: uuid.UUID) -> QuestionVersion:
    """A published question keeps showing its old version until the new one is checked and published."""
    question = await _locked_question(db, question_id)
    if question.origin == "PRACTICE" and content.option_e is not None:
        raise BadRequest("Practice questions have exactly four options.", code="OPTION_COUNT_INVALID")
    latest = await repo.latest_version(db, question.id)
    version = _new_version(question.id, latest.number + 1, content, actor_id)
    db.add(version)
    audit.record(db, action="question_bank.question.version_added", actor_id=actor_id, resource_type="question",
                 resource_id=question.id, details={"version": version.number})
    await db.commit()
    return version


async def _newest(db: AsyncSession, question: Question, number: int) -> QuestionVersion:
    version = await repo.latest_version(db, question.id)
    if version.number != number:
        raise Conflict("The question has a newer version. Reload and check that one.", code="QUESTION_VERSION_STALE")
    return version


async def validate_version(
    db: AsyncSession, question_id: uuid.UUID, data: ValidationIn, actor_id: uuid.UUID, *, is_owner: bool
) -> QuestionValidation:
    question = await _locked_question(db, question_id)
    version = await _newest(db, question, data.version)
    own = actor_id in (version.created_by, question.created_by)
    if own and not is_owner:
        raise Forbidden("A different staff member must check this question.")
    if data.chosen_option == "E" and version.option_e is None:
        raise BadRequest("This question has no option E.", code="OPTION_INVALID")
    passed = data.chosen_option == version.correct_option and data.single_answer and data.explanation_correct
    record = QuestionValidation(id=uuid.uuid4(), version_id=version.id, validator_id=actor_id, passed=passed,
                                owner_validated=own, **data.model_dump(exclude={"version"}))
    db.add(record)
    audit.record(db, action="question_bank.question.validated", actor_id=actor_id, resource_type="question",
                 resource_id=question.id,
                 details={"version": version.number, "passed": passed, **({"owner_validated": True} if own else {})})
    await db.commit()
    return record


async def publish(db: AsyncSession, question_id: uuid.UUID, number: int, actor_id: uuid.UUID | None) -> Question:
    """`actor_id` is None only for the background job, which publishes questions that passed the AI check."""
    unlocked = await repo.get_question(db, question_id)
    if unlocked is None:
        raise NotFound("Question not found.")
    # Source before question, the same order as withdraw_source, so the two cannot deadlock.
    source = await repo.get_source(db, unlocked.source_id, share=True)
    question = await _locked_question(db, question_id)
    if source.status != "APPROVED" or _expired(source):
        raise Conflict("The question's source must be approved and in date.", code="SOURCE_NOT_APPROVED")
    version = await _newest(db, question, number)
    if question.published_version_id == version.id:
        raise Conflict("This version is already published.", code="ALREADY_PUBLISHED")
    validation = await repo.latest_validation(db, version.id)
    if validation is None or not validation.passed:
        raise Conflict("This version has not passed an answer check.", code="VALIDATION_REQUIRED")
    await _require_exam_subject(db, question.examination_id, question.subject_id)
    await _require_topic(db, question.subject_id, question.topic_id, question.subtopic_id)
    if question.paper_id is not None:
        paper = await repo.get_paper(db, question.paper_id)
        if paper.status != "ACTIVE":
            raise Conflict("The question's paper is archived.", code="PAPER_INVALID")
    if question.origin == "PRACTICE" and await repo.published_duplicate(db, question, version.fingerprint):
        raise Conflict("The same question is already published.", code="DUPLICATE_QUESTION")
    question.status = "PUBLISHED"
    question.published_version_id = version.id
    question.published_validation_id = validation.id
    question.published_passed = True
    question.published_fingerprint = version.fingerprint
    audit.record(db, action="question_bank.question.published", actor_id=actor_id, resource_type="question",
                 resource_id=question.id, details={"version": version.number})
    await _commit(db, "The same question is already published.", "DUPLICATE_QUESTION")
    return question


async def withdraw(db: AsyncSession, question_id: uuid.UUID, reason: str, actor_id: uuid.UUID) -> Question:
    question = await _locked_question(db, question_id)
    if question.status != "PUBLISHED":
        raise Conflict("Only a published question can be withdrawn.")
    question.status = "WITHDRAWN"
    question.published_version_id = question.published_validation_id = None
    question.published_passed = question.published_fingerprint = None
    audit.record(db, action="question_bank.question.withdrawn", actor_id=actor_id, resource_type="question",
                 resource_id=question.id, details={"reason": reason})
    await db.commit()
    return question
