"""Staff question-bank API. Responses include correct answers, so nothing here may be opened to candidates."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.pagination import paginate
from app.core.schemas import Page, PageParams
from app.modules.question_bank import repository as repo
from app.modules.question_bank import service
from app.modules.question_bank.schemas import (
    Origin,
    PaperIn,
    PaperOut,
    PaperStatusIn,
    PublishIn,
    QuestionDetailOut,
    QuestionIn,
    QuestionOut,
    QuestionStatus,
    SourceIn,
    SourceOut,
    ValidationIn,
    ValidationOut,
    VersionIn,
    VersionOut,
    WithdrawIn,
)

admin_router = APIRouter(prefix="/admin/question-bank", tags=["admin: question bank"])

can_read = require_permission("questions.read")
can_write = require_permission("questions.write")
can_review = require_permission("questions.review")


@admin_router.get("/papers", response_model=Page[PaperOut])
async def list_papers(
    params: PageParams = Depends(),
    examination_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    year: int | None = Query(None, ge=1950, le=2100),
    _principal: Principal = Depends(can_read),
    db: AsyncSession = Depends(get_db),
):
    return await paginate(db, repo.papers(examination_id, subject_id, year), params)


@admin_router.post("/papers", response_model=PaperOut, status_code=201)
async def create_paper(body: PaperIn, principal: Principal = Depends(can_write), db: AsyncSession = Depends(get_db)):
    return await service.create_paper(db, body, principal.user.id)


@admin_router.patch("/papers/{paper_id}", response_model=PaperOut)
async def set_paper_status(
    paper_id: uuid.UUID,
    body: PaperStatusIn,
    principal: Principal = Depends(can_review),
    db: AsyncSession = Depends(get_db),
):
    return await service.set_paper_status(db, paper_id, body.status, principal.user.id)


@admin_router.get("/sources", response_model=Page[SourceOut])
async def list_sources(
    params: PageParams = Depends(),
    status: Literal["DRAFT", "APPROVED", "WITHDRAWN"] | None = None,
    _principal: Principal = Depends(can_read),
    db: AsyncSession = Depends(get_db),
):
    return await paginate(db, repo.sources(status), params)


@admin_router.post("/sources", response_model=SourceOut, status_code=201)
async def create_source(body: SourceIn, principal: Principal = Depends(can_write), db: AsyncSession = Depends(get_db)):
    return await service.create_source(db, body, principal.user.id)


@admin_router.post("/sources/{source_id}/approve", response_model=SourceOut)
async def approve_source(
    source_id: uuid.UUID, principal: Principal = Depends(can_review), db: AsyncSession = Depends(get_db)
):
    return await service.approve_source(db, source_id, principal.user.id, is_owner=principal.is_super_admin)


@admin_router.post("/sources/{source_id}/withdraw", response_model=SourceOut)
async def withdraw_source(
    source_id: uuid.UUID,
    body: WithdrawIn,
    principal: Principal = Depends(can_review),
    db: AsyncSession = Depends(get_db),
):
    return await service.withdraw_source(db, source_id, body.reason, principal.user.id)


@admin_router.get("/questions", response_model=Page[QuestionOut])
async def list_questions(
    params: PageParams = Depends(),
    examination_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    paper_id: uuid.UUID | None = None,
    status: QuestionStatus | None = None,
    origin: Origin | None = None,
    _principal: Principal = Depends(can_read),
    db: AsyncSession = Depends(get_db),
):
    stmt = repo.questions(examination_id=examination_id, subject_id=subject_id, topic_id=topic_id, paper_id=paper_id,
                          status=status, origin=origin)
    return await paginate(db, stmt, params)


@admin_router.post("/questions", response_model=QuestionOut, status_code=201)
async def create_question(
    body: QuestionIn, principal: Principal = Depends(can_write), db: AsyncSession = Depends(get_db)
):
    return await service.create_question(db, body, principal.user.id)


@admin_router.get("/questions/{question_id}", response_model=QuestionDetailOut)
async def get_question(
    question_id: uuid.UUID, _principal: Principal = Depends(can_read), db: AsyncSession = Depends(get_db)
):
    return await service.detail(db, question_id)


@admin_router.post("/questions/{question_id}/versions", response_model=VersionOut, status_code=201)
async def add_version(
    question_id: uuid.UUID,
    body: VersionIn,
    principal: Principal = Depends(can_write),
    db: AsyncSession = Depends(get_db),
):
    return await service.add_version(db, question_id, body, principal.user.id)


@admin_router.post("/questions/{question_id}/validations", response_model=ValidationOut, status_code=201)
async def validate_question(
    question_id: uuid.UUID,
    body: ValidationIn,
    principal: Principal = Depends(can_review),
    db: AsyncSession = Depends(get_db),
):
    return await service.validate_version(db, question_id, body, principal.user.id, is_owner=principal.is_super_admin)


@admin_router.post("/questions/{question_id}/publish", response_model=QuestionOut)
async def publish_question(
    question_id: uuid.UUID,
    body: PublishIn,
    principal: Principal = Depends(can_review),
    db: AsyncSession = Depends(get_db),
):
    return await service.publish(db, question_id, body.version, principal.user.id)


@admin_router.post("/questions/{question_id}/withdraw", response_model=QuestionOut)
async def withdraw_question(
    question_id: uuid.UUID,
    body: WithdrawIn,
    principal: Principal = Depends(can_review),
    db: AsyncSession = Depends(get_db),
):
    return await service.withdraw(db, question_id, body.reason, principal.user.id)
