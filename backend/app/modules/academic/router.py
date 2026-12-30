from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_active_verified
from app.core.rate_limit import rate_limit
from app.core.schemas import Page, PageParams
from app.modules.academic import service
from app.modules.academic.schemas import (
    BodyOut,
    CountryOut,
    ExaminationOut,
    SubjectSelectionCheckIn,
    SubjectSelectionCheckOut,
    SubtopicOut,
    TopicOut,
)

router = APIRouter(prefix="/academic", tags=["academic catalogue"])


class AcademicRoutes:
    @staticmethod
    @router.get(
        "/countries", response_model=Page[CountryOut], dependencies=[Depends(rate_limit("academic", 300, 60))]
    )
    async def list_countries(params: PageParams = Depends(), db: AsyncSession = Depends(get_db)):
        return await service.countries(db, params, active_only=True)

    @staticmethod
    @router.get(
        "/examination-bodies",
        response_model=Page[BodyOut],
        dependencies=[Depends(rate_limit("academic", 300, 60))],
    )
    async def list_bodies(
        params: PageParams = Depends(),
        country: str | None = Query(None, pattern=r"^[A-Z]{2}$"),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.bodies(db, params, active_only=True, country_code=country)

    @staticmethod
    @router.get(
        "/examinations",
        response_model=Page[ExaminationOut],
        dependencies=[Depends(rate_limit("academic", 300, 60))],
    )
    async def list_examinations(
        params: PageParams = Depends(), body_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db)
    ):
        return await service.examinations(db, params, active_only=True, body_id=body_id)

    @staticmethod
    @router.get(
        "/subjects", response_model=Page[BodyOut], dependencies=[Depends(rate_limit("academic", 300, 60))]
    )
    async def list_subjects(
        params: PageParams = Depends(),
        examination_id: uuid.UUID | None = None,
        db: AsyncSession = Depends(get_db),
    ):
        return await service.subjects(db, params, active_only=True, examination_id=examination_id)

    @staticmethod
    @router.post(
        "/examinations/{examination_id}/subject-selection-check",
        response_model=SubjectSelectionCheckOut,
        dependencies=[Depends(rate_limit("academic_subject_selection", 60, 60))],
        responses={
            401: {"description": "Authentication required."},
            403: {"description": "An active, verified account is required."},
            404: {"description": "Examination not found."},
            409: {"description": "Examination or selected subjects are inactive or not associated."},
        },
    )
    async def check_subject_selection(
        examination_id: uuid.UUID,
        body: SubjectSelectionCheckIn,
        _principal: Principal = Depends(require_active_verified),
        db: AsyncSession = Depends(get_db),
    ):
        return await service.check_subject_selection(db, examination_id, body.subject_ids)

    @staticmethod
    @router.get(
        "/topics", response_model=Page[TopicOut], dependencies=[Depends(rate_limit("academic", 300, 60))]
    )
    async def list_topics(
        params: PageParams = Depends(),
        subject_id: uuid.UUID | None = None,
        db: AsyncSession = Depends(get_db),
    ):
        return await service.topics(db, params, active_only=True, subject_id=subject_id)

    @staticmethod
    @router.get(
        "/subtopics",
        response_model=Page[SubtopicOut],
        dependencies=[Depends(rate_limit("academic", 300, 60))],
    )
    async def list_subtopics(
        params: PageParams = Depends(), topic_id: uuid.UUID | None = None, db: AsyncSession = Depends(get_db)
    ):
        return await service.subtopics(db, params, active_only=True, topic_id=topic_id)
