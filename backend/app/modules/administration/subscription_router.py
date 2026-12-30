from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission
from app.core.exceptions import Forbidden
from app.core.schemas import Page, PageParams
from app.modules.subscriptions.schemas import (
    ExamSubscriptionPlanIn,
    ExamSubscriptionPlanOut,
    ExamSubscriptionPlanScopeOut,
)
from app.modules.subscriptions.service import plan_service

router = APIRouter(prefix="/admin/exam-subscription-plans", tags=["admin: examination subscriptions"])


async def require_plan_manager(
    principal: Principal = Depends(require_permission("subscriptions.plans.manage")),
) -> Principal:
    if not principal.mfa_satisfied:
        raise Forbidden(
            "Verified MFA is required to manage subscription plans.", code="MFA_ENROLLMENT_REQUIRED"
        )
    return principal


class ExamSubscriptionPlanRoutes:
    @staticmethod
    @router.post("", response_model=ExamSubscriptionPlanOut, status_code=201)
    async def create(
        body: ExamSubscriptionPlanIn,
        principal: Principal = Depends(require_plan_manager),
        db: AsyncSession = Depends(get_db),
    ):
        return await plan_service.create(db, body, principal.user.id)

    @staticmethod
    @router.get("", response_model=Page[ExamSubscriptionPlanOut])
    async def list(
        params: PageParams = Depends(),
        _principal: Principal = Depends(require_plan_manager),
        db: AsyncSession = Depends(get_db),
    ):
        return await plan_service.list(db, params)

    @staticmethod
    @router.get("/{plan_id}/scope", response_model=ExamSubscriptionPlanScopeOut)
    async def scope(
        plan_id: uuid.UUID,
        _principal: Principal = Depends(require_plan_manager),
        db: AsyncSession = Depends(get_db),
    ):
        return await plan_service.scope(db, plan_id)

    @staticmethod
    @router.post("/{plan_id}/approve", response_model=ExamSubscriptionPlanOut)
    async def approve(
        plan_id: uuid.UUID,
        principal: Principal = Depends(require_plan_manager),
        db: AsyncSession = Depends(get_db),
    ):
        return await plan_service.transition(
            db, plan_id, principal.user.id, archive=False, is_owner=principal.is_super_admin
        )

    @staticmethod
    @router.post("/{plan_id}/archive", response_model=ExamSubscriptionPlanOut)
    async def archive(
        plan_id: uuid.UUID,
        principal: Principal = Depends(require_plan_manager),
        db: AsyncSession = Depends(get_db),
    ):
        return await plan_service.transition(db, plan_id, principal.user.id, archive=True)
