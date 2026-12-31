"""Staff API for question generation. Nothing here is open to candidates."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.pagination import paginate
from app.core.schemas import Page, PageParams
from app.modules.question_generation import service
from app.modules.question_generation.models import QuestionJob, SyllabusReference
from app.modules.question_generation.schemas import (
    CoverageList,
    JobOut,
    JobStatus,
    ReferenceIn,
    ReferenceOut,
    SettingIn,
    SettingOut,
    TopicList,
    TopicPatch,
)

admin_router = APIRouter(prefix="/admin/question-generation", tags=["admin: question generation"])

can_read = require_permission("questions.read")
can_review = require_permission("questions.review")


@admin_router.get("/coverage", response_model=CoverageList)
async def get_coverage(
    body: Literal["JAMB", "WAEC", "NECO"] | None = Query(default=None),
    _principal: Principal = Depends(can_read),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await service.coverage(db, body=body)}


@admin_router.get("/subjects/{examination_id}/{subject_id}/topics", response_model=TopicList)
async def list_topics(
    examination_id: uuid.UUID,
    subject_id: uuid.UUID,
    _principal: Principal = Depends(can_read),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await service.topic_counts(db, examination_id=examination_id, subject_id=subject_id)}


@admin_router.put("/subjects/{examination_id}/{subject_id}", response_model=SettingOut)
async def save_setting(
    examination_id: uuid.UUID,
    subject_id: uuid.UUID,
    body: SettingIn,
    principal: Principal = Depends(can_review),
    db: AsyncSession = Depends(get_db),
):
    return await service.save_setting(
        db, examination_id, subject_id, body, principal.user.id, is_owner=principal.is_super_admin
    )


@admin_router.patch("/topics/{examination_id}/{topic_id}", status_code=204)
async def change_topic(
    examination_id: uuid.UUID,
    topic_id: uuid.UUID,
    body: TopicPatch,
    principal: Principal = Depends(can_review),
    db: AsyncSession = Depends(get_db),
) -> None:
    await service.change_topic(db, examination_id, topic_id, body, principal.user.id)


@admin_router.get("/references", response_model=Page[ReferenceOut])
async def list_references(
    params: PageParams = Depends(), _principal: Principal = Depends(can_read), db: AsyncSession = Depends(get_db)
):
    return await paginate(db, select(SyllabusReference).order_by(SyllabusReference.created_at.desc()), params)


@admin_router.post("/references", response_model=ReferenceOut, status_code=201)
async def add_reference(
    body: ReferenceIn, principal: Principal = Depends(can_review), db: AsyncSession = Depends(get_db)
):
    return await service.add_reference(db, body, principal.user.id)


@admin_router.get("/jobs", response_model=Page[JobOut])
async def list_jobs(
    status: JobStatus | None = Query(default=None),
    params: PageParams = Depends(),
    _principal: Principal = Depends(can_read),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(QuestionJob).order_by(QuestionJob.created_at.desc(), QuestionJob.id)
    return await paginate(db, stmt.where(QuestionJob.status == status) if status else stmt, params)
