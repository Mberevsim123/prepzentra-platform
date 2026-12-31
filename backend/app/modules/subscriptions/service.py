from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import Conflict, Forbidden, NotFound
from app.core.schemas import PageParams
from app.core.time import utcnow
from app.modules.subscriptions.repository import ExamSubscriptionPlanRepository
from app.modules.subscriptions.schemas import ExamSubscriptionPlanIn


class ExamSubscriptionPlanService:
    def __init__(self, repository: ExamSubscriptionPlanRepository):
        self.repository = repository

    async def create(self, db: AsyncSession, data: ExamSubscriptionPlanIn, actor_id: uuid.UUID):
        active_ids = await self.repository.lock_active_examinations(db, data.examination_ids)
        if len(active_ids) != len(data.examination_ids):
            raise Conflict(
                "All selected examinations and their bodies must be active.", code="EXAM_SCOPE_INVALID"
            )
        return await self.repository.create(
            db, data.model_dump(exclude={"examination_ids"}), actor_id, active_ids
        )

    async def list(self, db: AsyncSession, params: PageParams):
        return await self.repository.list(db, params)

    async def scope(self, db: AsyncSession, plan_id: uuid.UUID):
        scope = await self.repository.get_scope(db, plan_id)
        if scope is None:
            raise NotFound("Subscription plan not found.")
        return scope

    async def transition(self, db: AsyncSession, plan_id: uuid.UUID, actor_id: uuid.UUID, *, archive: bool, is_owner: bool = False):
        """`is_owner`: the super admin may approve a plan they created; it is marked and audited."""
        plan = await self.repository.lock(db, plan_id)
        if plan is None:
            raise NotFound("Subscription plan not found.")
        if archive:
            if plan.status != "APPROVED":
                raise Conflict("Only approved plans can be archived.")
            plan.status = "ARCHIVED"
            action = "exam_subscription.plan.archived"
        else:
            if plan.status != "DRAFT":
                raise Conflict("Only draft plans can be approved.")
            own = plan.created_by == actor_id
            if own and not is_owner:
                raise Forbidden("A different manager must approve this plan.")
            scope = await self.repository.get_scope(db, plan.id)
            ids = scope["examination_ids"]
            if (plan.scope_kind == "SELECTED" and not ids) or (plan.scope_kind == "ALL" and ids):
                raise Conflict("The plan scope is invalid.", code="EXAM_SCOPE_INVALID")
            active_ids = await self.repository.lock_active_examinations(db, ids)
            if len(active_ids) != len(ids):
                raise Conflict(
                    "All selected examinations and their bodies must be active.", code="EXAM_SCOPE_INVALID"
                )
            plan.status = "APPROVED"
            plan.reviewed_by = actor_id
            plan.owner_approved = own
            plan.reviewed_at = utcnow()
            action = "exam_subscription.plan.approved"
        return await self.repository.save_transition(db, plan, actor_id, action)


plan_service = ExamSubscriptionPlanService(ExamSubscriptionPlanRepository())
