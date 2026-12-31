from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.pagination import paginate
from app.core.schemas import PageParams
from app.modules.academic.models import Examination, ExaminationBody
from app.modules.audit import service as audit
from app.modules.subscriptions.models import ExamSubscriptionPlan, ExamSubscriptionPlanExamination


class ExamSubscriptionPlanRepository:
    async def lock_active_examinations(self, db: AsyncSession, ids: list[uuid.UUID]) -> list[uuid.UUID]:
        if not ids:
            return []
        statement = (
            select(Examination.id)
            .join(ExaminationBody, Examination.body_id == ExaminationBody.id)
            .where(
                Examination.id.in_(ids), Examination.status == "ACTIVE", ExaminationBody.status == "ACTIVE"
            )
            .order_by(Examination.id)
            .with_for_update(read=True, of=(Examination, ExaminationBody))
        )
        return list(await db.scalars(statement))

    async def create(
        self, db: AsyncSession, data: dict, actor_id: uuid.UUID, examination_ids: list[uuid.UUID]
    ) -> ExamSubscriptionPlan:
        plan = ExamSubscriptionPlan(**data, created_by=actor_id)
        db.add(plan)
        await db.flush()
        db.add_all(
            [
                ExamSubscriptionPlanExamination(plan_id=plan.id, examination_id=exam_id)
                for exam_id in examination_ids
            ]
        )
        audit.record(
            db,
            action="exam_subscription.plan.created",
            actor_id=actor_id,
            resource_type="exam_subscription_plan",
            resource_id=plan.id,
        )
        await db.commit()
        return plan

    async def get_scope(self, db: AsyncSession, plan_id: uuid.UUID):
        plan = await db.get(ExamSubscriptionPlan, plan_id)
        if plan is None:
            return None
        ids = list(
            await db.scalars(
                select(ExamSubscriptionPlanExamination.examination_id)
                .where(ExamSubscriptionPlanExamination.plan_id == plan_id)
                .order_by(ExamSubscriptionPlanExamination.examination_id)
            )
        )
        return {"plan_id": plan.id, "scope_kind": plan.scope_kind, "examination_ids": ids}

    async def list(self, db: AsyncSession, params: PageParams):
        statement = select(ExamSubscriptionPlan).order_by(
            ExamSubscriptionPlan.created_at.desc(), ExamSubscriptionPlan.id
        )
        return await paginate(db, statement, params)

    async def lock(self, db: AsyncSession, plan_id: uuid.UUID) -> ExamSubscriptionPlan | None:
        return await db.get(ExamSubscriptionPlan, plan_id, with_for_update=True, populate_existing=True)

    async def save_transition(
        self, db: AsyncSession, plan: ExamSubscriptionPlan, actor_id: uuid.UUID, action: str
    ) -> ExamSubscriptionPlan:
        audit.record(
            db,
            action=action,
            actor_id=actor_id,
            resource_type="exam_subscription_plan",
            resource_id=plan.id,
            details={"owner_approved": True} if plan.owner_approved else None,
        )
        await db.commit()
        return plan
