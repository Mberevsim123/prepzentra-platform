"""Administrative APIs for identity, audit and operations. Other admin surfaces live in their modules'
`admin_router` objects and are mounted under /admin as well. This router owns no data: every handler delegates
to the owning module's service (identity, audit, operations, events)."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.dependencies import Principal, require_permission, require_step_up
from app.core.exceptions import NotFound
from app.core.rate_limit import client_ip
from app.core.schemas import Message, Page, PageParams
from app.events import outbox
from app.events.schemas import OutboxOut
from app.modules.administration import service
from app.modules.administration.schemas import CustomerOverviewOut, DashboardOut, MfaResetIn
from app.modules.audit import service as audit
from app.modules.audit.schemas import AuditOut
from app.modules.identity import service as identity
from app.modules.identity.schemas import (
    RoleChangeIn,
    RoleOut,
    StaffCreateIn,
    StaffCreateOut,
    StatusChangeIn,
    UserOut,
)
from app.modules.operations import service as operations
from app.modules.operations.schemas import (
    DataExportOut,
    ErasureIn,
    SupportAdminOut,
    SupportAssignIn,
    SupportUpdateIn,
)

router = APIRouter(prefix="/admin", tags=["administration"])


# ------------------------------------------------------------------------------------------ users & roles
@router.get("/customers", response_model=Page[UserOut])
async def list_customers(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
                   status: str | None = Query(None, pattern="^[A-Z_]{3,32}$"), sort: str | None = None,
                   principal: Principal = Depends(require_permission("users.read")), db: AsyncSession = Depends(get_db)):
    return await identity.list_users(db, params, q=q, role=None, status=status, sort=sort)


@router.get("/users", response_model=Page[UserOut])
async def list_users(params: PageParams = Depends(), q: str | None = Query(None, max_length=100),
               role: str | None = Query(None, max_length=32), status: str | None = Query(None, pattern="^[A-Z_]{3,32}$"),
               principal: Principal = Depends(require_permission("users.read")), db: AsyncSession = Depends(get_db)):
    return await identity.list_users(db, params, q=q, role=role, status=status)


@router.get("/users/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, principal: Principal = Depends(require_permission("users.read")),
             db: AsyncSession = Depends(get_db)) -> UserOut:
    return await identity.user_out(db, await identity.get_user(db, user_id))


@router.post("/users/{user_id}/roles", response_model=UserOut)
async def change_roles(user_id: uuid.UUID, body: RoleChangeIn,
                 principal: Principal = Depends(require_permission("roles.assign")),
                 _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)) -> UserOut:
    user = await identity.assign_role(db, actor=principal.user, user_id=user_id, role_name=body.role,
                                remove=body.action == "remove")
    return await identity.user_out(db, user)


@router.post("/staff", response_model=StaffCreateOut, status_code=201)
async def create_staff(body: StaffCreateIn, request: Request,
                 principal: Principal = Depends(require_permission("roles.assign")),
                 _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)) -> StaffCreateOut:
    user, created, invite_sent = await identity.create_staff_account(
        db, actor=principal.user, email=body.email, full_name=body.full_name, roles=list(body.roles),
        temporary_password=body.temporary_password, ip=client_ip(request))
    return StaffCreateOut(user=await identity.user_out(db, user), created=created, invite_sent=invite_sent)


@router.post("/users/{user_id}/status", response_model=UserOut)
async def change_status(user_id: uuid.UUID, body: StatusChangeIn,
                  principal: Principal = Depends(require_permission("users.manage")),
                  db: AsyncSession = Depends(get_db)) -> UserOut:
    user = await identity.set_account_status(db, actor=principal.user, user_id=user_id, status=body.status, reason=body.reason)
    return await identity.user_out(db, user)


@router.post("/users/{user_id}/sessions/revoke", response_model=Message)
async def revoke_user_sessions(user_id: uuid.UUID, principal: Principal = Depends(require_permission("users.manage")),
                         db: AsyncSession = Depends(get_db)) -> Message:
    n = await identity.admin_revoke_sessions(db, principal.user.id, user_id)
    return Message(message=f"Revoked {n} session(s).")


@router.get("/users/{user_id}/overview", response_model=CustomerOverviewOut)
async def customer_overview(user_id: uuid.UUID, principal: Principal = Depends(require_permission("users.read")),
                      db: AsyncSession = Depends(get_db)):
    """Account, orders, payments, downloads, receipts and support tickets — limited to the viewer's permissions."""
    return await service.customer_overview(db, principal, user_id)


@router.post("/users/{user_id}/unlock", response_model=UserOut)
async def unlock_user(user_id: uuid.UUID, principal: Principal = Depends(require_permission("users.security")),
                db: AsyncSession = Depends(get_db)) -> UserOut:
    return await identity.user_out(db, await identity.admin_unlock(db, principal.user, user_id))


@router.post("/users/{user_id}/mfa/reset", response_model=UserOut)
async def reset_mfa(user_id: uuid.UUID, body: MfaResetIn, principal: Principal = Depends(require_permission("users.security")),
              _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)) -> UserOut:
    """Lost authenticator. Requires a recent step-up by the acting administrator."""
    return await identity.user_out(db, await identity.admin_reset_mfa(db, principal.user, user_id, body.reason))


@router.post("/users/{user_id}/password-reset", response_model=Message, status_code=202)
async def send_password_reset(user_id: uuid.UUID, principal: Principal = Depends(require_permission("users.security")),
                        db: AsyncSession = Depends(get_db)) -> Message:
    await identity.admin_send_password_reset(db, principal.user, user_id)
    return Message(message="A password reset link has been e-mailed to the user.")


@router.post("/users/{user_id}/verification/resend", response_model=Message, status_code=202)
async def resend_verification(user_id: uuid.UUID, principal: Principal = Depends(require_permission("users.manage")),
                        db: AsyncSession = Depends(get_db)) -> Message:
    await identity.admin_resend_verification(db, principal.user, user_id)
    return Message(message="A new verification link has been e-mailed to the user.")


@router.get("/users/{user_id}/data-export", response_model=DataExportOut)
async def export_user_data(user_id: uuid.UUID, principal: Principal = Depends(require_permission("privacy.manage")),
                     _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)):
    """Fulfil a data-subject access request on the customer's behalf (audited as a staff export)."""
    return await operations.data_export(db, user_id, actor_id=principal.user.id)


@router.post("/users/{user_id}/erase")
async def erase_user(user_id: uuid.UUID, body: ErasureIn, principal: Principal = Depends(require_permission("privacy.manage")),
               _: Principal = Depends(require_step_up), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Irreversibly erase a customer's personal data (NDPA). Financial records are retained."""
    return await operations.erase_account(db, principal.user, user_id, body.reason, body.support_request_id)


@router.get("/dashboard", response_model=DashboardOut)
async def dashboard(principal: Principal = Depends(require_permission("admin.access")), db: AsyncSession = Depends(get_db)):
    """Work queues for the signed-in staff member."""
    return await service.dashboard(db, principal)


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(principal: Principal = Depends(require_permission("roles.assign")), db: AsyncSession = Depends(get_db)):
    return await identity.list_roles(db)


# ------------------------------------------------------------------------------------------ audit
@router.get("/audit", response_model=Page[AuditOut])
async def read_audit(params: PageParams = Depends(), action: str | None = Query(None, max_length=100),
               actor_id: uuid.UUID | None = None, resource_type: str | None = Query(None, max_length=64),
               resource_id: str | None = Query(None, max_length=64),
               principal: Principal = Depends(require_permission("audit.read")), db: AsyncSession = Depends(get_db)):
    return await audit.list_events(db, params, action=action, actor_id=actor_id, resource_type=resource_type,
                             resource_id=resource_id)


# ------------------------------------------------------------------------------------------ operations
@router.get("/operations/events", response_model=Page[OutboxOut])
async def list_events(params: PageParams = Depends(), status: Literal["PENDING", "PROCESSING", "DONE", "FAILED"] | None = None,
                principal: Principal = Depends(require_permission("operations.manage")), db: AsyncSession = Depends(get_db)):
    return await outbox.list_events(db, params, status)


@router.post("/operations/events/{event_id}/retry", response_model=Message)
async def retry_event(event_id: uuid.UUID, principal: Principal = Depends(require_permission("operations.manage")),
                db: AsyncSession = Depends(get_db)) -> Message:
    if not await outbox.retry_failed(db, event_id):
        raise NotFound("Failed event not found.")
    audit.record(db, action="operations.event_retry", actor_id=principal.user.id, resource_type="outbox_event",
                 resource_id=event_id)
    await db.commit()
    return Message(message="Event re-queued.")


@router.get("/operations/summary")
async def operations_summary(principal: Principal = Depends(require_permission("operations.manage")),
                       db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    return {"outbox": await outbox.status_counts(db)}


# ------------------------------------------------------------------------------------------ support desk
@router.get("/support/requests", response_model=Page[SupportAdminOut])
async def list_support(params: PageParams = Depends(),
                 status: Literal["OPEN", "IN_PROGRESS", "RESOLVED", "CLOSED"] | None = None,
                 category: Literal["general", "payment", "download", "data_request", "account"] | None = None,
                 assigned_to: uuid.UUID | None = None, user_id: uuid.UUID | None = None,
                 principal: Principal = Depends(require_permission("support.manage")), db: AsyncSession = Depends(get_db)):
    return await operations.list_support_requests(db, params, status, category=category, assigned_to=assigned_to,
                                            user_id=user_id)


@router.get("/support/requests/{request_id}", response_model=SupportAdminOut)
async def get_support(request_id: uuid.UUID, principal: Principal = Depends(require_permission("support.manage")),
                db: AsyncSession = Depends(get_db)):
    return await operations.get_support_request(db, request_id)


@router.post("/support/requests/{request_id}/assign", response_model=SupportAdminOut)
async def assign_support(request_id: uuid.UUID, body: SupportAssignIn,
                   principal: Principal = Depends(require_permission("support.manage")), db: AsyncSession = Depends(get_db)):
    return await operations.assign_support_request(db, principal.user.id, request_id, body.assignee_id)


@router.patch("/support/requests/{request_id}", response_model=SupportAdminOut)
async def update_support(request_id: uuid.UUID, body: SupportUpdateIn,
                   principal: Principal = Depends(require_permission("support.manage")), db: AsyncSession = Depends(get_db)):
    return await operations.update_support_request(db, principal.user.id, request_id, body.status, body.resolution)
