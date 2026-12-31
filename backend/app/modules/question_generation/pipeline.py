"""Background question jobs: write, check with a second AI provider, compare on the server, publish.

Candidates never wait for any of this; practice reads only published questions. Models propose text and answers.
This code alone decides what is saved, passes and is published. No database transaction is open during a model call.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import random
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.time import utcnow
from app.integrations.ai.gateway import get_gateway
from app.integrations.ai.types import AIError, CompletionRequest, Message
from app.integrations.web.fetch import WebFetchError, get_fetcher
from app.modules.academic.models import (
    Examination,
    ExaminationBody,
    ExaminationSubject,
    Subject,
    Subtopic,
    Topic,
)
from app.modules.agents import guard, policy
from app.modules.agents.catalog import system_prompt
from app.modules.agents.models import Agent, AgentStatus, AgentUsageRecord
from app.modules.agents.orchestrator import daily_cost_usd
from app.modules.audit import service as audit
from app.modules.question_bank import service as bank
from app.modules.question_bank.models import Question, QuestionValidation, QuestionVersion
from app.modules.question_bank.schemas import VersionIn
from app.modules.question_generation import checks, prompts
from app.modules.question_generation.models import ExamTopic, PracticeSetting, QuestionJob, SyllabusReference
from app.modules.question_generation.service import original_source, topic_shortfalls

log = get_logger(__name__)

LEASE = timedelta(minutes=20)
QUEUE_LOCK = 7_310_001  # advisory lock: one planner or claimer at a time
MAX_SYLLABUS_CHARS = 60_000
MAX_PDF_PAGES = 150
SHOWN_EXISTING = 40  # existing questions shown to the writer and reviewer; the server compares with all of them
RESTING = timedelta(hours=24)  # a topic whose last jobs published nothing is left alone this long
RESTING_AFTER = 3
WRITER, ANSWERER, REVIEWER, RESEARCHER = "question-generation", "answer-verification", "question-qa", "exam-research"
SPENDERS = (WRITER, ANSWERER, REVIEWER, RESEARCHER)


class JobLost(Exception):
    """Another runner owns the job now."""


class JobPaused(Exception):
    """Not a failure: try again after `until`."""

    def __init__(self, code: str, message: str, until: datetime) -> None:
        super().__init__(message)
        self.code, self.message, self.until = code, message, until


class JobError(Exception):
    def __init__(self, code: str, message: str, *, retry: bool = False) -> None:
        super().__init__(message)
        self.code, self.message, self.retry = code, message, retry


def _tomorrow() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1, minutes=1)


# ------------------------------------------------------------------------------- queue
async def plan() -> int:
    """Queue work for the topics that are furthest behind. Safe to run on every tick and every worker."""
    async with SessionLocal() as db:
        await db.execute(select(func.pg_advisory_xact_lock(QUEUE_LOCK)))
        waiting = await db.scalar(select(func.count()).select_from(QuestionJob).where(
            QuestionJob.kind == "GENERATE", QuestionJob.status.in_(("QUEUED", "RUNNING"))))
        room = settings.QUESTION_JOB_QUEUE_LIMIT - int(waiting or 0)
        added = 0
        try:
            await original_source(db)
        except AppError:
            return 0  # never switched on, or staff withdrew the AI questions
        for row in await topic_shortfalls(db) if room > 0 else []:
            if added >= room:
                break
            recent = (await db.scalars(
                select(QuestionJob.published).where(
                    QuestionJob.examination_id == row.examination_id, QuestionJob.topic_id == row.topic_id,
                    QuestionJob.finished_at > utcnow() - RESTING)
                .order_by(QuestionJob.finished_at.desc()).limit(RESTING_AFTER))).all()
            if len(recent) == RESTING_AFTER and not any(recent):
                continue  # keeps failing: do not spend the day's budget on it
            done = await db.execute(insert(QuestionJob).values(
                id=uuid.uuid4(), kind="GENERATE", examination_id=row.examination_id, subject_id=row.subject_id,
                topic_id=row.topic_id, requested=min(settings.QUESTION_BATCH_SIZE, row.missing), created_at=utcnow(),
                updated_at=utcnow()).on_conflict_do_nothing().returning(QuestionJob.id))
            added += done.scalar_one_or_none() is not None
        await db.commit()
    return added


async def _recover(db: AsyncSession) -> None:
    """A worker died mid-job. Saved drafts are kept, so the next run continues from them."""
    stale = (await db.scalars(select(QuestionJob).where(
        QuestionJob.status == "RUNNING", QuestionJob.lease_until < utcnow()).with_for_update(skip_locked=True))).all()
    for job in stale:
        await _failed_once(db, job, "WORKER_LOST", "The worker stopped before finishing.", retry=True)


async def _failed_once(db: AsyncSession, job: QuestionJob, code: str, message: str, *, retry: bool) -> None:
    job.attempts += 1
    job.lease_until = None
    job.error_code, job.error_message = code, message[:300]
    if retry and job.attempts < settings.QUESTION_JOB_MAX_ATTEMPTS:
        job.status = "QUEUED"
        job.not_before = utcnow() + timedelta(minutes=2**job.attempts)
        return
    job.status, job.finished_at = "FAILED", utcnow()
    if job.kind == "RESEARCH":
        await db.execute(update(SyllabusReference).where(SyllabusReference.id == job.reference_id)
                         .values(status="FAILED", content=None))
    audit.record(db, action="question_generation.job_failed", outcome="FAILURE", resource_type="question_job",
                 resource_id=job.id, details={"kind": job.kind, "code": code})


async def _claim() -> list[tuple[uuid.UUID, int]]:
    async with SessionLocal() as db:
        await db.execute(select(func.pg_advisory_xact_lock(QUEUE_LOCK)))
        await _recover(db)
        await db.flush()
        running = await db.scalar(
            select(func.count()).select_from(QuestionJob).where(QuestionJob.status == "RUNNING"))
        free = settings.QUESTION_JOB_CONCURRENCY - int(running or 0)
        claimed = []
        if free > 0:
            due = (await db.scalars(
                select(QuestionJob)
                .where(QuestionJob.status == "QUEUED",
                       or_(QuestionJob.not_before.is_(None), QuestionJob.not_before <= utcnow()))
                .order_by((QuestionJob.kind == "GENERATE"), QuestionJob.created_at)
                .limit(free).with_for_update(skip_locked=True))).all()
            for job in due:
                job.status, job.lease_until, job.not_before = "RUNNING", utcnow() + LEASE, None
                job.runs += 1
                claimed.append((job.id, job.runs))
        await db.commit()
        return claimed


async def run_jobs() -> int:
    """Scheduled job. Does nothing while agents are switched off or no AI provider is available."""
    async with SessionLocal() as db:
        enabled, _ = await policy.agents_enabled(db)
    if not enabled:
        return 0
    await plan()
    claimed = await _claim()
    await asyncio.gather(*(_run(job_id, run) for job_id, run in claimed))
    return len(claimed)


async def _own(db: AsyncSession, job_id: uuid.UUID, run: int) -> QuestionJob:
    """Lock the job, and make sure this runner still holds it, before writing anything."""
    job = await db.get(QuestionJob, job_id, with_for_update=True, populate_existing=True)
    if job is None or job.status != "RUNNING" or job.runs != run:
        raise JobLost
    job.lease_until = utcnow() + LEASE
    return job


async def _run(job_id: uuid.UUID, run: int) -> None:
    try:
        async with SessionLocal() as db:
            kind = (await _own(db, job_id, run)).kind
        await (_research if kind == "RESEARCH" else _generate)(job_id, run)
    except JobLost:
        log.info("question_job_lost", job_id=str(job_id))
    except Exception as exc:  # noqa: BLE001 - every outcome is recorded on the job
        if isinstance(exc, AppError):  # a rule refused it, such as a withdrawn source: trying again will not help
            exc = JobError(exc.code, exc.message)
        if not isinstance(exc, (JobPaused, JobError)):
            log.error("question_job_error", job_id=str(job_id), exc_info=exc)
        async with SessionLocal() as db:
            try:
                job = await _own(db, job_id, run)
            except JobLost:
                return
            if isinstance(exc, JobPaused):
                job.status, job.lease_until, job.not_before = "QUEUED", None, exc.until
                job.error_code, job.error_message = exc.code, exc.message
            elif isinstance(exc, JobError):
                await _failed_once(db, job, exc.code, exc.message, retry=exc.retry)
            else:
                await _failed_once(db, job, "UNEXPECTED", type(exc).__name__, retry=True)
            await db.commit()


# ------------------------------------------------------------------------------- limits and model calls
async def _allowed(db: AsyncSession, job: QuestionJob, slugs: tuple[str, ...]) -> list[Agent]:
    """Every switch and limit, checked before each model call and again before publishing."""
    enabled, why = await policy.agents_enabled(db)
    if not enabled:
        raise JobPaused("AGENTS_DISABLED", why or "Agents are switched off.", utcnow() + timedelta(minutes=5))
    agents = {a.slug: a for a in (await db.scalars(select(Agent).where(Agent.slug.in_({*slugs, *SPENDERS})))).all()}
    for slug in slugs:
        if slug not in agents or agents[slug].status != AgentStatus.ACTIVE:
            raise JobPaused("AGENT_INACTIVE", f"The {slug} agent is paused.", utcnow() + timedelta(hours=1))
    if job.kind == "GENERATE":
        on = await db.scalar(
            select(PracticeSetting.auto_generate)
            .join(ExamTopic, (ExamTopic.examination_id == PracticeSetting.examination_id)
                  & (ExamTopic.subject_id == PracticeSetting.subject_id))
            .where(PracticeSetting.examination_id == job.examination_id,
                   PracticeSetting.subject_id == job.subject_id,
                   ExamTopic.topic_id == job.topic_id, ExamTopic.status == "ACTIVE"))
        if not on:
            raise JobError("SWITCHED_OFF", "Generation was switched off for this subject or topic.")
    return [agents[s] for s in slugs]


async def _check_budget(db: AsyncSession, agent: Agent) -> None:
    spent = await db.scalar(
        select(func.coalesce(func.sum(AgentUsageRecord.cost_usd), 0)).join(Agent, Agent.id == AgentUsageRecord.agent_id)
        .where(Agent.slug.in_(SPENDERS),
               AgentUsageRecord.created_at >= datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)))
    over = (
        Decimal(str(spent)) >= Decimal(str(settings.QUESTION_AI_DAILY_BUDGET_USD))
        or await daily_cost_usd(db) >= Decimal(str(settings.AGENT_DAILY_COST_LIMIT_USD))
        or (agent.daily_budget_usd is not None and await daily_cost_usd(db, agent.id) >= agent.daily_budget_usd)
    )
    if over:
        raise JobPaused("DAILY_LIMIT", "Today's AI spending limit was reached.", _tomorrow())


async def _ask[T: BaseModel](job_id: uuid.UUID, run: int, slugs: tuple[str, ...], instructions: str, data: str,
                             model: type[T], *, exclude: str | None = None) -> tuple[T, str, str]:
    """One model call, charged to the first agent. `exclude` is the provider that may not check its own work."""
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        agents = await _allowed(db, job, slugs)
        await _check_budget(db, agents[0])
        await db.commit()
    prompt = "\n\n".join(a.system_prompt for a in agents) + "\n\n" + instructions
    try:
        result = await get_gateway().complete(
            CompletionRequest(system=system_prompt(prompt), messages=[Message(role="user", text=data)],
                              max_tokens=settings.QUESTION_AI_MAX_OUTPUT_TOKENS, effort="medium"),
            prefer=agents[0].provider_preference, exclude=exclude)
    except AIError as exc:
        raise JobError("PROVIDER_UNAVAILABLE", str(exc), retry=True) from exc
    async with SessionLocal() as db:  # what was spent is recorded even if the job has moved on
        db.add(AgentUsageRecord(task_id=None, agent_id=agents[0].id, provider=result.provider, model=result.model[:80],
                                input_tokens=result.usage.input_tokens, output_tokens=result.usage.output_tokens,
                                cost_usd=Decimal(str(result.cost_usd))))
        await db.execute(update(QuestionJob).where(QuestionJob.id == job_id)
                         .values(cost_usd=QuestionJob.cost_usd + Decimal(str(result.cost_usd))))
        await db.commit()
    parsed = checks.parse(result.text, model)
    if parsed is None:
        raise JobError("UNUSABLE_REPLY", f"{result.provider} did not return the requested format.", retry=True)
    return parsed, result.provider, result.model[:80]


def _block(tag: str, value: Any) -> str:
    """Untrusted data for a prompt. Angle brackets are escaped, so the data cannot close its own block."""
    text = json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    return f"<{tag}>\n{text}\n</{tag}>"


# ------------------------------------------------------------------------------- research: syllabus to topics
def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    pages = PdfReader(io.BytesIO(data)).pages
    if len(pages) > MAX_PDF_PAGES:
        raise ValueError("too many pages")
    return "\n".join(page.extract_text() or "" for page in pages)


async def _syllabus_text(reference: SyllabusReference) -> str:
    if reference.content:
        return reference.content
    try:
        if reference.url.lower().split("?")[0].endswith(".pdf"):
            data = await get_fetcher().fetch_pdf(reference.url)
            return await asyncio.wait_for(asyncio.to_thread(_pdf_text, data), 60)
        return (await get_fetcher().fetch(reference.url)).text
    except WebFetchError as exc:
        raise JobError("FETCH_FAILED", str(exc), retry=True) from exc
    except Exception as exc:  # noqa: BLE001 - pypdf raises many types on damaged files
        raise JobError("PDF_UNREADABLE", "The PDF could not be read. Paste its text instead.") from exc


async def _research(job_id: uuid.UUID, run: int) -> None:
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        reference = await db.get(SyllabusReference, job.reference_id)
        exam = await _exam_label(db, job)
        await db.commit()
    source = (await _syllabus_text(reference)).strip()
    if len(source) < 100:
        raise JobError("NO_TEXT", "The syllabus has no readable text. It may be a scan; paste its text instead.")
    if len(source) > MAX_SYLLABUS_CHARS:
        raise JobError("TOO_LONG", f"The syllabus is over {MAX_SYLLABUS_CHARS:,} characters. Paste only this subject's part.")
    if guard.detect_injection(source):
        raise JobError("SUSPICIOUS_TEXT", "The syllabus contains text that looks like instructions to an AI.")

    found, _, _ = await _ask(job_id, run, (RESEARCHER,), prompts.RESEARCH,
                             _block("task", exam) + "\n" + _block("syllabus", source), checks.TopicsOut)
    kept = [t for t in found.topics[:40] if checks.topic_code(t.name) and checks.grounded(t, source)]
    if not kept:
        raise JobError("NO_TOPICS", "No topic could be matched to the syllabus text.", retry=True)

    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        await _allowed(db, job, (RESEARCHER,))
        saved = 0
        for item in kept:
            code = checks.topic_code(item.name)
            await db.execute(insert(Topic).values(id=uuid.uuid4(), subject_id=job.subject_id, code=code, name=item.name,
                                                  status="ACTIVE", created_at=utcnow(), updated_at=utcnow())
                             .on_conflict_do_nothing())
            topic = await db.scalar(select(Topic).where(Topic.subject_id == job.subject_id, Topic.code == code))
            if topic.status != "ACTIVE":
                continue  # staff archived it
            outline = item.name if checks.copied(item.outline, source) else item.outline
            saved += 1
            row = insert(ExamTopic).values(
                examination_id=job.examination_id, topic_id=topic.id, subject_id=job.subject_id, outline=outline,
                reference_id=job.reference_id, status="ACTIVE", created_at=utcnow(), updated_at=utcnow())
            # An updated syllabus refreshes the outline; a topic staff archived stays archived.
            await db.execute(row.on_conflict_do_update(
                index_elements=["examination_id", "topic_id"],
                set_={"outline": outline, "reference_id": job.reference_id, "updated_at": utcnow()}))
            for name in item.subtopics[:12]:
                if (sub := checks.topic_code(name)) and checks.supported(name, source):
                    await db.execute(insert(Subtopic).values(
                        id=uuid.uuid4(), topic_id=topic.id, code=sub, name=name, status="ACTIVE", created_at=utcnow(),
                        updated_at=utcnow()).on_conflict_do_nothing())
        reference = await db.get(SyllabusReference, job.reference_id)
        reference.status, reference.content = "READY", None
        reference.content_hash = hashlib.sha256(source.encode()).hexdigest()
        job.discarded = min(len(found.topics) - saved, 1000)
        _done(job)
        audit.record(db, action="question_generation.topics_found", resource_type="question_job", resource_id=job.id,
                     details={"topics": saved, "refused": job.discarded})
        await db.commit()


def _done(job: QuestionJob) -> None:
    job.status, job.finished_at, job.lease_until = "DONE", utcnow(), None
    job.error_code = job.error_message = None


# ------------------------------------------------------------------------------- generate, check, publish
async def _exam_label(db: AsyncSession, job: QuestionJob) -> dict[str, str]:
    body, exam, subject, label = (await db.execute(
        select(ExaminationBody.code, Examination.name, Subject.name, ExaminationSubject.display_name)
        .select_from(ExaminationSubject)
        .join(Examination, Examination.id == ExaminationSubject.examination_id)
        .join(ExaminationBody, ExaminationBody.id == Examination.body_id)
        .join(Subject, Subject.id == ExaminationSubject.subject_id)
        .where(ExaminationSubject.examination_id == job.examination_id,
               ExaminationSubject.subject_id == job.subject_id))).one()
    return {"body": body, "examination": exam, "subject": label or subject}


async def _published_wording(db: AsyncSession, job: QuestionJob) -> list[str]:
    """Question, right answer and passage of everything published in this subject; this topic first."""
    versions = (await db.scalars(
        select(QuestionVersion).join(Question, Question.published_version_id == QuestionVersion.id)
        .where(Question.examination_id == job.examination_id, Question.subject_id == job.subject_id)
        .order_by((Question.topic_id == job.topic_id).desc(), Question.created_at.desc()))).all()
    return [_wording(v) for v in versions]


def _wording(v: QuestionVersion | VersionIn) -> str:
    """What makes a question itself. The answer counts: grammar questions often share the same wording."""
    return " ".join([v.stem, getattr(v, f"option_{v.correct_option.lower()}"), v.passage or ""]).strip()


async def _task(db: AsyncSession, job: QuestionJob) -> dict[str, Any]:
    topic, outline = (await db.execute(
        select(Topic.name, ExamTopic.outline).join(ExamTopic, ExamTopic.topic_id == Topic.id)
        .where(ExamTopic.examination_id == job.examination_id, Topic.id == job.topic_id))).one()
    return {**await _exam_label(db, job), "topic": topic, "outline": outline}


async def _generate(job_id: uuid.UUID, run: int) -> None:
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        task, drafted = await _task(db, job), job.drafted_at is not None
        await db.commit()
    if not drafted:
        await _write(job_id, run, task)
    await _check(job_id, run, task)
    await _publish(job_id, run)


async def _write(job_id: uuid.UUID, run: int, task: dict[str, Any]) -> None:
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        requested = job.requested
        subtopics = dict((await db.execute(select(Subtopic.name, Subtopic.id).where(
            Subtopic.topic_id == job.topic_id, Subtopic.status == "ACTIVE").order_by(Subtopic.name))).all())
        existing = await _published_wording(db, job)
        await original_source(db)  # nothing to publish under: stop before spending money
        await db.commit()
    data = "\n".join([_block("task", {**task, "questions_wanted": requested, "subtopics": list(subtopics)}),
                      _block("existing", [s[:300] for s in existing[:SHOWN_EXISTING]])])
    reply, provider, model = await _ask(job_id, run, (WRITER, f"exam-{task['body'].lower()}"), prompts.GENERATE, data,
                                        checks.DraftsOut)
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        await _allowed(db, job, (WRITER,))
        source = await original_source(db)
        known = await _published_wording(db, job)
        reasons: list[str] = []
        for item in reply.questions[:requested]:
            draft, reason = checks.read_draft(item)
            if draft is None:
                reasons.append(reason or "malformed")
                continue
            content = checks.to_version(draft, random.sample(range(4), 4))  # noqa: S311 - spreads answers over A to D
            if any(checks.similar(_wording(content), other) for other in known):
                reasons.append("repeats another question")
                continue
            known.append(_wording(content))
            question = Question(id=uuid.uuid4(), examination_id=job.examination_id, subject_id=job.subject_id,
                                topic_id=job.topic_id, subtopic_id=subtopics.get(draft.subtopic or ""),
                                origin="PRACTICE", created_with="AI", source_id=source.id, generation_job_id=job.id)
            db.add(question)
            await db.flush()
            db.add(QuestionVersion(question_id=question.id, number=1, **content.model_dump(),
                                   fingerprint=bank.fingerprint(content), ai_provider=provider, ai_model=model))
        job.discarded, job.drafted_at = len(reasons), utcnow()
        audit.record(db, action="question_generation.drafted", resource_type="question_job", resource_id=job.id,
                     details={"provider": provider, "saved": len(reply.questions[:requested]) - len(reasons),
                              "discarded": reasons})
        await db.commit()


def _only[T](items: list[T], key: str) -> T | None:
    """The single reply for this question. A missing or repeated id counts as no answer."""
    found = [i for i in items if i.id == key]  # type: ignore[attr-defined]
    return found[0] if len(found) == 1 else None


async def _check(job_id: uuid.UUID, run: int, task: dict[str, Any]) -> None:
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        checked = select(QuestionValidation.version_id)
        drafts = (await db.scalars(
            select(QuestionVersion).join(Question, Question.id == QuestionVersion.question_id)
            .where(Question.generation_job_id == job.id, Question.status == "DRAFT", QuestionVersion.number == 1,
                   QuestionVersion.ai_provider.is_not(None), QuestionVersion.id.not_in(checked))
            .order_by(QuestionVersion.id))).all()
        existing = await _published_wording(db, job)
        await db.commit()
    if not drafts:
        return
    author = drafts[0].ai_provider

    # First check: answer the question. The stored answer and explanation are not sent, and the options are in a new
    # order, so agreement cannot come from seeing or guessing the original letter.
    blind, letters = [], {}
    for n, v in enumerate(drafts, 1):
        order = random.sample("ABCD", 4)  # noqa: S311 - not a secret
        letters[str(n)] = order
        blind.append({"id": str(n), "passage": v.passage, "question": v.stem,
                      "options": {shown: getattr(v, f"option_{real.lower()}")
                                  for shown, real in zip("ABCD", order, strict=True)}})
    answers, provider, model = await _ask(job_id, run, (ANSWERER,), prompts.ANSWER, _block("questions", blind),
                                          checks.AnswersOut, exclude=author)

    # Second check: explanation, topic, clarity, standard and repeats.
    full = [{"id": str(n), "passage": v.passage, "question": v.stem,
             "options": [getattr(v, f"option_{o}") for o in "abcd"],
             "marked_answer": getattr(v, f"option_{v.correct_option.lower()}"), "explanation": v.explanation}
            for n, v in enumerate(drafts, 1)]
    data = "\n".join([_block("task", task), _block("existing", [s[:300] for s in existing[:SHOWN_EXISTING]]),
                      _block("questions", full)])
    reviews, _, _ = await _ask(job_id, run, (REVIEWER, f"exam-{task['body'].lower()}"), prompts.REVIEW, data,
                               checks.ReviewsOut, exclude=author)

    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        for n, v in enumerate(drafts, 1):
            answer, review = _only(answers.answers, str(n)), _only(reviews.reviews, str(n))
            chosen = "ABCD".index(answer.choice) if answer and answer.choice else None
            chosen_option = letters[str(n)][chosen] if chosen is not None else None
            single = bool(answer and answer.one_correct and answer.sure)
            explained = bool(review and review.answer_correct and review.explanation_correct)
            quality = bool(review and review.quality_ok())
            passed = chosen_option == v.correct_option and single and explained and quality
            db.add(QuestionValidation(
                version_id=v.id, method="AI", ai_provider=provider, ai_model=model, chosen_option=chosen_option,
                single_answer=single, explanation_correct=explained, quality_ok=quality, passed=passed,
                owner_validated=False, notes=(review.note.strip()[:1000] or None) if review else "No review returned."))
        await db.commit()


async def _publish(job_id: uuid.UUID, run: int) -> None:
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        await _allowed(db, job, (WRITER, ANSWERER, REVIEWER))
        ready = (await db.scalars(
            select(Question.id).join(QuestionVersion, QuestionVersion.question_id == Question.id)
            .join(QuestionValidation, QuestionValidation.version_id == QuestionVersion.id)
            .where(Question.generation_job_id == job.id, Question.status == "DRAFT",
                   QuestionValidation.method == "AI", QuestionValidation.passed))).all()
        exam_id, subject_id = job.examination_id, job.subject_id
        await db.commit()
    for question_id in ready:
        async with SessionLocal() as db:
            # One at a time per subject, so two topics cannot publish nearly the same question together.
            await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(f"publish:{exam_id}:{subject_id}"))))
            version = await db.scalar(select(QuestionVersion).where(QuestionVersion.question_id == question_id,
                                                                    QuestionVersion.number == 1))
            if any(checks.similar(_wording(version), w) for w in await _published_wording(db, job)):
                log.info("question_not_published", question_id=str(question_id), code="SIMILAR_QUESTION")
                continue
            try:
                # The same rules as staff publishing: newest version, latest check passed, source and topic in force.
                await bank.publish(db, question_id, 1, None)
            except AppError as exc:
                log.info("question_not_published", question_id=str(question_id), code=exc.code)
    async with SessionLocal() as db:
        job = await _own(db, job_id, run)
        job.published = int(await db.scalar(select(func.count()).select_from(Question).where(
            Question.generation_job_id == job.id, Question.status == "PUBLISHED")) or 0)
        _done(job)
        audit.record(db, action="question_generation.job_finished", resource_type="question_job", resource_id=job.id,
                     details={"published": job.published, "cost_usd": str(job.cost_usd)})
        await db.commit()
