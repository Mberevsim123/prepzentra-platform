"""Candidate practice routes, and the staff queue of reported questions."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Path, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.pagination import paginate
from app.core.rate_limit import hit, rate_limit
from app.core.schemas import Page, PageParams
from app.modules.practice import repository as repo
from app.modules.practice import service
from app.modules.practice.models import PracticeSession, QuestionReport
from app.modules.practice.schemas import (
    AnswerIn,
    AnswerOut,
    BookmarkOut,
    ExamOut,
    ProgressOut,
    PublicExamOut,
    QuestionOut,
    ReportIn,
    ReportOut,
    ReportReceivedOut,
    ResolveIn,
    SessionDetailOut,
    SessionIn,
    SessionOut,
    SubjectChoicesOut,
    TopicProgressOut,
)

router = APIRouter(prefix="/practice", tags=["examination practice"])
admin_router = APIRouter(prefix="/admin/question-reports", tags=["admin: question reports"])

public_router = APIRouter(prefix="/practice", tags=["examination practice"])

candidate = require_permission("practice.use")
can_review = require_permission("questions.review")
Position = Path(ge=1, le=200)


def limited(bucket: str, limit: int, seconds: int):
    """The signed-in candidate, with a limit per account: people often share one address at a school or café."""

    async def dependency(principal: Principal = Depends(candidate)) -> Principal:
        await hit(f"practice_{bucket}", str(principal.user.id), limit, seconds)
        return principal

    return dependency


reading = limited("read", 120, 60)
answering = limited("answer", 60, 60)
starting = limited("start", 30, 3600)
reporting = limited("report", 20, 3600)


@public_router.get("/catalogue", response_model=list[PublicExamOut],
                   dependencies=[Depends(rate_limit("practice_catalogue", 300, 60))])
async def catalogue(db: AsyncSession = Depends(get_db)):
    return await service.catalogue(db)


@router.get("/examinations", response_model=list[ExamOut])
async def examinations(principal: Principal = Depends(reading), db: AsyncSession = Depends(get_db)):
    return await service.examinations(db, principal.user.id)


@router.get("/examinations/{examination_id}/subjects/{subject_id}", response_model=SubjectChoicesOut)
async def choices(examination_id: uuid.UUID, subject_id: uuid.UUID, _principal: Principal = Depends(reading),
                  db: AsyncSession = Depends(get_db)):
    return await service.choices(db, examination_id, subject_id)


@router.post("/sessions", response_model=SessionDetailOut, status_code=201)
async def start(body: SessionIn, principal: Principal = Depends(starting), db: AsyncSession = Depends(get_db)):
    return await service.start(db, principal.user.id, body)


@router.get("/sessions", response_model=Page[SessionOut])
async def history(
    examination_id: uuid.UUID | None = Query(default=None),
    status: Literal["ACTIVE", "COMPLETED"] | None = Query(default=None),
    params: PageParams = Depends(),
    principal: Principal = Depends(reading),
    db: AsyncSession = Depends(get_db),
):
    await service.close_overdue(db, principal.user.id)
    stmt = select(PracticeSession).where(PracticeSession.user_id == principal.user.id)
    if examination_id:
        stmt = stmt.where(PracticeSession.examination_id == examination_id)
    if status:
        stmt = stmt.where(PracticeSession.status == status)
    return await paginate(db, stmt.order_by(PracticeSession.created_at.desc(), PracticeSession.id), params)


@router.get("/sessions/{session_id}", response_model=SessionDetailOut)
async def get_session(session_id: uuid.UUID, principal: Principal = Depends(reading), db: AsyncSession = Depends(get_db)):
    return await service.get(db, principal.user.id, session_id)


@router.get("/sessions/{session_id}/questions/{position}", response_model=QuestionOut)
async def get_question(session_id: uuid.UUID, position: int = Position, principal: Principal = Depends(reading),
                       db: AsyncSession = Depends(get_db)):
    return await service.question(db, principal.user.id, session_id, position)


@router.put("/sessions/{session_id}/questions/{position}/answer", response_model=AnswerOut)
async def answer(session_id: uuid.UUID, body: AnswerIn, position: int = Position,
                 principal: Principal = Depends(answering), db: AsyncSession = Depends(get_db)):
    return await service.answer(db, principal.user.id, session_id, position, body.option)


@router.post("/sessions/{session_id}/finish", response_model=SessionDetailOut)
async def finish(session_id: uuid.UUID, principal: Principal = Depends(reading), db: AsyncSession = Depends(get_db)):
    return await service.finish(db, principal.user.id, session_id)


@router.get("/progress/{examination_id}", response_model=ProgressOut)
async def progress(examination_id: uuid.UUID, principal: Principal = Depends(reading), db: AsyncSession = Depends(get_db)):
    await service.close_overdue(db, principal.user.id)
    return {"subjects": await repo.progress(db, principal.user.id, examination_id, None)}


@router.get("/progress/{examination_id}/{subject_id}", response_model=TopicProgressOut)
async def topic_progress(examination_id: uuid.UUID, subject_id: uuid.UUID, principal: Principal = Depends(reading),
                         db: AsyncSession = Depends(get_db)):
    await service.close_overdue(db, principal.user.id)
    return {"topics": await repo.progress(db, principal.user.id, examination_id, subject_id)}


@router.get("/bookmarks", response_model=Page[BookmarkOut])
async def bookmarks(examination_id: uuid.UUID, subject_id: uuid.UUID, params: PageParams = Depends(),
                    principal: Principal = Depends(reading), db: AsyncSession = Depends(get_db)):
    return await service.list_bookmarks(db, principal.user.id, examination_id, subject_id, params)


@router.put("/bookmarks/{question_id}", status_code=204)
async def add_bookmark(question_id: uuid.UUID, principal: Principal = Depends(reading), db: AsyncSession = Depends(get_db)) -> None:
    await service.add_bookmark(db, principal.user.id, question_id)


@router.delete("/bookmarks/{question_id}", status_code=204)
async def remove_bookmark(question_id: uuid.UUID, principal: Principal = Depends(reading), db: AsyncSession = Depends(get_db)) -> None:
    await service.remove_bookmark(db, principal.user.id, question_id)


@router.post("/questions/{question_id}/reports", response_model=ReportReceivedOut, status_code=201)
async def report(question_id: uuid.UUID, body: ReportIn, principal: Principal = Depends(reporting),
                 db: AsyncSession = Depends(get_db)):
    return await service.report(db, principal.user.id, question_id, body)


# ------------------------------------------------------------------------------- staff
@admin_router.get("", response_model=Page[ReportOut])
async def list_reports(status: Literal["OPEN", "UPHELD", "DISMISSED"] | None = Query(default="OPEN"),
                       params: PageParams = Depends(), _principal: Principal = Depends(can_review),
                       db: AsyncSession = Depends(get_db)):
    """Oldest first. The reporter's identity is not shown: it does not help to judge the question."""
    stmt = select(QuestionReport).order_by(QuestionReport.created_at, QuestionReport.id)
    return await paginate(db, stmt.where(QuestionReport.status == status) if status else stmt, params)


@admin_router.post("/{report_id}/resolve", response_model=ReportOut)
async def resolve(report_id: uuid.UUID, body: ResolveIn, principal: Principal = Depends(can_review),
                  db: AsyncSession = Depends(get_db)):
    return await service.resolve_report(db, report_id, body, principal.user.id)
