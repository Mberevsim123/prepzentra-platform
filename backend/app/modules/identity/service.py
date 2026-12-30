"""Identity business logic: registration, verification, sessions, password recovery, MFA, roles, profiles."""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pyotp
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound, Unauthorized, ValidationFailed
from app.core.logging import get_logger
from app.core.schemas import PageParams
from app.core.security import (
    encrypt_field,
    generate_token,
    hash_password_async,
    hash_token,
    password_needs_rehash,
    password_problems,
    verify_password_async,
)
from app.core.time import utcnow
from app.events.outbox import emit
from app.modules.audit import service as audit
from app.modules.identity.models import GoogleIdentity, ResetToken, Role, User, UserStatus, VerificationToken
from app.modules.identity.models import Session as UserSession
from app.modules.identity.permissions import SUPER_ADMIN
from app.modules.identity.repository import (
    MfaRepository,
    OneTimeTokenRepository,
    RoleRepository,
    SessionRepository,
    UserRepository,
)
from app.modules.identity.schemas import RoleOut, SessionOut, UserOut

log = get_logger(__name__)

MAX_FAILED_LOGINS = 10
LOCKOUT_MINUTES = 15
PROFILE_FIELDS = ("full_name", "phone", "region", "state_of_origin")


def normalise_email(email: str) -> str:
    return email.strip().lower()


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    return await UserRepository(db).by_email(normalise_email(email))


async def get_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await UserRepository(db).get(user_id)
    if user is None:
        raise NotFound("User not found.")
    return user


@dataclass(frozen=True)
class Contact:
    """What other modules (notifications, fulfilment) may know about a user — nothing more."""

    user_id: uuid.UUID
    email: str
    full_name: str | None
    verified: bool = False
    phone: str | None = None


async def get_contact(db: AsyncSession, user_id: uuid.UUID) -> Contact | None:
    user = await UserRepository(db).get(user_id)
    return Contact(user.id, user.email, user.full_name, user.verified_at is not None, user.phone) if user else None


async def _role(db: AsyncSession, name: str) -> Role:
    role = await RoleRepository(db).by_name(name)
    if role is None:
        raise NotFound(f"Role '{name}' does not exist.", code="ROLE_NOT_FOUND")
    return role


# --------------------------------------------------------------------------- registration / verification
async def register(db: AsyncSession, *, email: str, password: str, full_name: str | None, phone: str | None, ip: str | None,
             region: str | None = None, state_of_origin: str | None = None) -> None:
    email = normalise_email(email)
    problems = password_problems(password, email)
    if problems:
        raise ValidationFailed("Password does not meet requirements.", code="WEAK_PASSWORD", details=problems)
    users = UserRepository(db)
    password_hash = await hash_password_async(password)  # computed on every path so timing does not reveal existing accounts
    existing = await users.by_email(email)
    if existing is not None:
        # Anti-enumeration: identical response; the owner is notified instead.
        await emit(db, "user.security_alert", {"user_id": existing.id, "reason": "registration_attempt_existing_account"})
        audit.record(db, action="identity.register", outcome="DUPLICATE", actor_id=existing.id, ip_address=ip)
        await db.commit()
        return
    user = User(email=email, password_hash=password_hash, full_name=full_name, phone=phone, region=region,
                state_of_origin=state_of_origin, password_changed_at=utcnow())
    try:
        await users.add_and_flush(user)
    except IntegrityError:
        await db.rollback()  # concurrent registration of the same address: same neutral response
        return
    RoleRepository(db).add_link(user.id, (await _role(db, "customer")).id)
    await _issue_verification(db, user)
    from app.modules.operations.service import record_consent

    record_consent(db, user_id=user.id, purpose="terms_and_privacy", granted=True, ip=ip)
    audit.record(db, action="identity.register", actor_id=user.id, resource_type="user", resource_id=user.id, ip_address=ip)
    await db.commit()


async def _issue_verification(db: AsyncSession, user: User) -> None:
    token = generate_token()
    OneTimeTokenRepository(db, VerificationToken).add(
        user.id, hash_token(token), utcnow() + timedelta(hours=settings.VERIFICATION_TOKEN_HOURS))
    await emit(db, "user.registered", {"user_id": user.id, "token_enc": encrypt_field(token, "outbox.token")})


async def resend_verification(db: AsyncSession, email: str) -> None:
    user = await get_user_by_email(db, email)
    if user is None or user.verified_at is not None:
        return
    await OneTimeTokenRepository(db, VerificationToken).invalidate_open(user.id, utcnow())
    await _issue_verification(db, user)
    await db.commit()


async def verify_email(db: AsyncSession, token: str) -> None:
    vt = await OneTimeTokenRepository(db, VerificationToken).by_hash_for_update(hash_token(token))
    if vt is None or vt.used_at is not None or vt.expires_at < utcnow():
        raise BadRequest("Verification link is invalid or has expired.", code="INVALID_TOKEN")
    user = await UserRepository(db).get(vt.user_id)
    vt.used_at = utcnow()
    if user.verified_at is None:
        user.verified_at = utcnow()
    if user.status == UserStatus.PENDING_VERIFICATION:
        user.status = UserStatus.ACTIVE
    await emit(db, "user.email_verified", {"user_id": user.id}, dedupe_key=f"user.email_verified:{user.id}")
    audit.record(db, action="identity.verify_email", actor_id=user.id, resource_type="user", resource_id=user.id)
    await db.commit()


# --------------------------------------------------------------------------- sessions
@dataclass
class IssuedSession:
    session: UserSession
    token: str


def _is_privileged(user: User) -> bool:
    return any(r.is_privileged for r in user.roles)


def _is_super_admin(user: User) -> bool:
    return any(r.name == SUPER_ADMIN for r in user.roles)


async def super_admin_exists(db: AsyncSession) -> bool:
    role = await RoleRepository(db).by_name(SUPER_ADMIN)
    return role is not None and await RoleRepository(db).has_members(role.id)


def _guard_super_admin(actor: User, target: User) -> None:
    """Only a super administrator may act on a super administrator's account (status, MFA, password reset, unlock,
    erasure)."""
    if _is_super_admin(target) and not _is_super_admin(actor):
        raise Forbidden("Only a super administrator can do this.", code="SUPER_ADMIN_REQUIRED")


def _require_super_admin(actor: User) -> None:
    """Roles are assigned by the super administrator alone, whatever permissions a role row grants."""
    if not _is_super_admin(actor):
        raise Forbidden("Only a super administrator can do this.", code="SUPER_ADMIN_REQUIRED")


def session_is_live(s: UserSession) -> bool:
    now = utcnow()
    if s.revoked_at is not None or s.expires_at <= now:
        return False
    idle = settings.PRIVILEGED_SESSION_IDLE_MINUTES if s.privileged else settings.SESSION_IDLE_MINUTES
    return s.last_seen_at + timedelta(minutes=idle) > now


async def resolve_session(db: AsyncSession, token: str) -> tuple[UserSession, User] | None:
    """Authenticate an opaque session token: live session + usable account, else None."""
    s = await SessionRepository(db).by_token_hash(hash_token(token))
    if s is None or not session_is_live(s):
        return None
    user = await UserRepository(db).get(s.user_id)
    if user is None or user.status in (UserStatus.SUSPENDED, UserStatus.DELETED):
        return None
    now = utcnow()
    if (now - s.last_seen_at).total_seconds() > 60:
        s.last_seen_at = now
        await db.commit()
    return s, user


async def create_session(db: AsyncSession, user: User, *, ip: str | None, user_agent: str | None,
                   mfa_verified: bool = False) -> IssuedSession:
    privileged = _is_privileged(user)
    factor = await MfaRepository(db).factor(user.id, confirmed_only=True)
    if factor is None and settings.SUPER_ADMIN_MFA_EXEMPT and _is_super_admin(user):
        mfa_verified = True  # owner exemption: the single super admin may operate without MFA
    hours = settings.PRIVILEGED_SESSION_ABSOLUTE_HOURS if privileged else settings.SESSION_ABSOLUTE_HOURS
    now = utcnow()
    token = generate_token()
    s = UserSession(
        user_id=user.id, token_hash=hash_token(token), created_at=now, last_seen_at=now,
        expires_at=now + timedelta(hours=hours), privileged=privileged, mfa_required=factor is not None,
        mfa_verified_at=now if mfa_verified else None, step_up_at=now if mfa_verified else None,
        ip_address=ip, user_agent=(user_agent or "")[:300] or None,
    )
    await SessionRepository(db).add_and_flush(s)
    return IssuedSession(session=s, token=token)


def revoke_session(db: AsyncSession, session: UserSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        session.revoke_reason = reason


async def revoke_all_sessions(db: AsyncSession, user_id: uuid.UUID, reason: str, *, except_id: uuid.UUID | None = None) -> int:
    return await SessionRepository(db).revoke_all(user_id, reason, utcnow(), except_id)


async def login(db: AsyncSession, *, email: str, password: str, ip: str | None, user_agent: str | None) -> IssuedSession:
    users = UserRepository(db)
    user = await users.by_email(normalise_email(email))
    now = utcnow()
    generic = Unauthorized("Invalid email or password.", code="INVALID_CREDENTIALS")
    if user is None:
        await verify_password_async(None, password)  # equalise timing
        audit.record(db, action="identity.login", outcome="FAILURE", details={"reason": "unknown_account"}, ip_address=ip)
        await db.commit()
        raise generic
    if user.locked_until and user.locked_until > now:
        audit.record(db, action="identity.login", outcome="LOCKED", actor_id=user.id, ip_address=ip)
        await db.commit()
        raise Unauthorized("Account temporarily locked. Try again later or reset your password.", code="ACCOUNT_LOCKED")
    if not await verify_password_async(user.password_hash, password):
        if await users.increment_failed_logins(user.id) >= MAX_FAILED_LOGINS:
            await users.lock(user.id, now + timedelta(minutes=LOCKOUT_MINUTES))
            await emit(db, "user.security_alert", {"user_id": user.id, "reason": "account_locked"})
        audit.record(db, action="identity.login", outcome="FAILURE", actor_id=user.id, ip_address=ip)
        await db.commit()
        raise generic
    if user.status in (UserStatus.SUSPENDED, UserStatus.DELETED):
        audit.record(db, action="identity.login", outcome="DENIED", actor_id=user.id, details={"status": user.status},
                     ip_address=ip)
        await db.commit()
        raise Forbidden("This account is not available.", code="ACCOUNT_SUSPENDED")
    if password_needs_rehash(user.password_hash):
        user.password_hash = await hash_password_async(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    issued = await create_session(db, user, ip=ip, user_agent=user_agent)
    if _is_super_admin(user):
        # Compensating control for the MFA exemption: the owner hears about every super admin sign-in.
        await emit(db, "user.security_alert", {"user_id": user.id, "reason": "super_admin_signin", "ip": ip})
    audit.record(db, action="identity.login", actor_id=user.id, resource_type="session", resource_id=issued.session.id,
                 details={"mfa_required": issued.session.mfa_required}, ip_address=ip)
    await db.commit()
    return issued


async def google_login(db: AsyncSession, *, subject: str, email: str, name: str | None, ip: str | None,
                       user_agent: str | None, authoritative_email: bool = False) -> IssuedSession:
    """Sign in by Google subject; link only verified accounts whose email Google authoritatively controls."""
    identity = await db.get(GoogleIdentity, subject)
    if identity is not None:
        user = await get_user(db, identity.user_id)
    else:
        email = normalise_email(email)
        user = await UserRepository(db).by_email(email)
        is_new = user is None
        if user is not None and (not authoritative_email or user.verified_at is None or user.status != UserStatus.ACTIVE):
            raise Conflict("An account already uses this email. Sign in using your existing method.",
                           code="GOOGLE_ACCOUNT_EXISTS")
        try:
            if user is None:
                user = User(email=email, password_hash=await hash_password_async(generate_token()),
                            full_name=name[:200] if name else None, status=UserStatus.ACTIVE, verified_at=utcnow())
                await UserRepository(db).add_and_flush(user)
                RoleRepository(db).add_link(user.id, (await _role(db, "customer")).id)
                from app.modules.operations.service import record_consent

                record_consent(db, user_id=user.id, purpose="terms_and_privacy", granted=True, ip=ip)
            db.add(GoogleIdentity(subject=subject, user_id=user.id))
            await db.flush()
        except IntegrityError:
            await db.rollback()
            identity = await db.get(GoogleIdentity, subject)
            if identity is None:
                raise Conflict("An account already uses this email. Sign in using your existing method.",
                               code="GOOGLE_ACCOUNT_EXISTS")
            user = await get_user(db, identity.user_id)
        else:
            audit.record(db, action="identity.register_google" if is_new else "identity.link_google",
                         actor_id=user.id, resource_type="user",
                         resource_id=user.id, ip_address=ip)
        # Refresh the roles relationship after assigning the customer role.
        user = await get_user(db, user.id)
        await db.refresh(user, attribute_names=["roles"])
    if user.status != UserStatus.ACTIVE or user.verified_at is None:
        raise Forbidden("This account is not available.", code="ACCOUNT_SUSPENDED")
    user.last_login_at = utcnow()
    issued = await create_session(db, user, ip=ip, user_agent=user_agent)
    if _is_super_admin(user):
        await emit(db, "user.security_alert", {"user_id": user.id, "reason": "super_admin_signin", "ip": ip})
    audit.record(db, action="identity.login", actor_id=user.id, resource_type="session", resource_id=issued.session.id,
                 details={"method": "google", "mfa_required": issued.session.mfa_required}, ip_address=ip)
    await db.commit()
    return issued


async def logout(db: AsyncSession, session: UserSession) -> None:
    revoke_session(db, session, "logout")
    audit.record(db, action="identity.logout", actor_id=session.user_id, resource_type="session", resource_id=session.id)
    await db.commit()


async def list_live_sessions(db: AsyncSession, user_id: uuid.UUID, current_id: uuid.UUID) -> list[SessionOut]:
    out = []
    for s in await SessionRepository(db).unrevoked_for_user(user_id):
        if session_is_live(s):
            o = SessionOut.model_validate(s)
            o.current = s.id == current_id
            out.append(o)
    return out


async def revoke_own_session(db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    s = await SessionRepository(db).get(session_id)
    if s is None or s.user_id != user_id:
        raise NotFound("Session not found.")  # no cross-account existence leak
    revoke_session(db, s, "user_revoked")
    audit.record(db, action="identity.session_revoked", actor_id=user_id, resource_type="session", resource_id=s.id)
    await db.commit()


async def revoke_other_sessions(db: AsyncSession, user_id: uuid.UUID, current_id: uuid.UUID) -> int:
    n = await revoke_all_sessions(db, user_id, "user_revoked_others", except_id=current_id)
    audit.record(db, action="identity.sessions_revoked", actor_id=user_id, details={"count": n})
    await db.commit()
    return n


async def admin_revoke_sessions(db: AsyncSession, actor_id: uuid.UUID, user_id: uuid.UUID) -> int:
    await get_user(db, user_id)
    n = await revoke_all_sessions(db, user_id, "admin_revoked")
    audit.record(db, action="identity.admin_sessions_revoked", actor_id=actor_id, resource_type="user",
                 resource_id=user_id, details={"count": n})
    await db.commit()
    return n


# --------------------------------------------------------------------------- profile
async def update_profile(db: AsyncSession, user: User, changes: dict[str, Any]) -> User:
    unknown = set(changes) - set(PROFILE_FIELDS)
    if unknown:  # defence in depth behind the StrictModel allow-list
        raise BadRequest("Unsupported profile fields.", details=sorted(unknown))
    for k, v in changes.items():
        setattr(user, k, v)
    audit.record(db, action="identity.profile_update", actor_id=user.id, details={"fields": sorted(changes)})
    await db.commit()
    return user


async def users_out(db: AsyncSession, users: Sequence[User]) -> list[UserOut]:
    """Serialise users with one extra query for the whole batch (roles are selectin-loaded)."""
    mfa = await MfaRepository(db).enabled_user_ids(u.id for u in users)
    return [UserOut(id=u.id, email=u.email, full_name=u.full_name, phone=u.phone, region=u.region,
                    state_of_origin=u.state_of_origin, status=u.status, verified_at=u.verified_at,
                    created_at=u.created_at, roles=[r.name for r in u.roles], mfa_enabled=u.id in mfa)
            for u in users]


async def user_out(db: AsyncSession, user: User) -> UserOut:
    return (await users_out(db, [user]))[0]


async def list_users(db: AsyncSession, params: PageParams, *, q: str | None, role: str | None, status: str | None,
               sort: str | None = None) -> dict[str, Any]:
    from app.core.pagination import apply_sort

    repo = UserRepository(db)
    stmt = repo.search_stmt(q=q, role=role, status=status)
    stmt = apply_sort(stmt, sort, {"created_at": User.created_at, "email": User.email}, User.created_at.desc())
    return await repo.page(stmt, params, lambda rows: users_out(db, rows))


async def list_roles(db: AsyncSession) -> list[RoleOut]:
    return [RoleOut(name=r.name, description=r.description, permissions=sorted(p.code for p in r.permissions))
            for r in await RoleRepository(db).all_ordered()]


# --------------------------------------------------------------------------- password recovery
async def request_password_reset(db: AsyncSession, email: str, ip: str | None) -> None:
    user = await get_user_by_email(db, email)
    if user is None or user.status == UserStatus.DELETED:
        return
    await _issue_reset(db, user)
    audit.record(db, action="identity.password_reset_request", actor_id=user.id, ip_address=ip)
    await db.commit()


async def _issue_reset(db: AsyncSession, user: User, *, invite_by: str | None = None) -> None:
    """Password-set link. A staff invitation uses the same one-time token with a longer life and its own email."""
    tokens = OneTimeTokenRepository(db, ResetToken)
    await tokens.invalidate_open(user.id, utcnow())
    token = generate_token()
    ttl = timedelta(hours=settings.STAFF_INVITE_HOURS) if invite_by else timedelta(minutes=settings.RESET_TOKEN_MINUTES)
    tokens.add(user.id, hash_token(token), utcnow() + ttl)
    payload = {"user_id": user.id, "token_enc": encrypt_field(token, "outbox.token")}
    if invite_by:
        await emit(db, "user.staff_invited", {**payload, "invited_by": invite_by})
    else:
        await emit(db, "user.password_reset_requested", payload)


async def reset_password(db: AsyncSession, token: str, new_password: str, ip: str | None) -> None:
    rt = await OneTimeTokenRepository(db, ResetToken).by_hash_for_update(hash_token(token))
    if rt is None or rt.used_at is not None or rt.expires_at < utcnow():
        raise BadRequest("Reset link is invalid or has expired.", code="INVALID_TOKEN")
    user = await UserRepository(db).get(rt.user_id)
    problems = password_problems(new_password, user.email)
    if problems:
        raise ValidationFailed("Password does not meet requirements.", code="WEAK_PASSWORD", details=problems)
    rt.used_at = utcnow()
    await _set_password(db, user, new_password)
    user.locked_until = None
    user.failed_login_count = 0
    await revoke_all_sessions(db, user.id, "password_reset")
    audit.record(db, action="identity.password_reset", actor_id=user.id, ip_address=ip)
    await db.commit()


async def _set_password(db: AsyncSession, user: User, new_password: str) -> None:
    user.password_hash = await hash_password_async(new_password)
    user.password_changed_at = utcnow()
    await emit(db, "user.password_changed", {"user_id": user.id})


async def change_password(db: AsyncSession, user: User, session: UserSession, current: str, new: str) -> None:
    if not await verify_password_async(user.password_hash, current):
        audit.record(db, action="identity.password_change", outcome="FAILURE", actor_id=user.id)
        await db.commit()
        raise Unauthorized("Current password is incorrect.", code="INVALID_CREDENTIALS")
    problems = password_problems(new, user.email)
    if problems:
        raise ValidationFailed("Password does not meet requirements.", code="WEAK_PASSWORD", details=problems)
    await _set_password(db, user, new)
    await revoke_all_sessions(db, user.id, "password_changed", except_id=session.id)
    audit.record(db, action="identity.password_change", actor_id=user.id)
    await db.commit()


async def purge_expired_tokens(db: AsyncSession, older_than_days: int = 30) -> int:
    cutoff = utcnow() - timedelta(days=older_than_days)
    n = await OneTimeTokenRepository(db, VerificationToken).purge_expired(cutoff)
    n += await OneTimeTokenRepository(db, ResetToken).purge_expired(cutoff)
    n += await SessionRepository(db).purge_expired(cutoff)
    await db.commit()
    return n


# --------------------------------------------------------------------------- MFA (TOTP)
def _totp(secret: str) -> pyotp.TOTP:
    return pyotp.TOTP(secret, issuer=settings.APP_NAME)


async def mfa_enabled(db: AsyncSession, user_id: uuid.UUID) -> bool:
    return await MfaRepository(db).factor(user_id, confirmed_only=True) is not None


async def mfa_enroll(db: AsyncSession, user: User) -> tuple[str, str]:
    repo = MfaRepository(db)
    factor = await repo.factor(user.id)
    if factor and factor.confirmed_at:
        raise Conflict("MFA is already enabled.", code="MFA_ALREADY_ENABLED")
    secret = pyotp.random_base32()
    if factor is None:
        from app.modules.identity.models import MfaFactor

        repo.add(MfaFactor(user_id=user.id, totp_secret=secret))
    else:
        factor.totp_secret = secret
    await db.commit()
    return secret, _totp(secret).provisioning_uri(name=user.email, issuer_name=settings.APP_NAME)


def _check_totp(factor: Any, code: str) -> bool:
    totp = _totp(factor.totp_secret)
    now_step = int(utcnow().timestamp()) // 30
    for offset in (-1, 0, 1):
        step = now_step + offset
        if secrets.compare_digest(totp.at(step * 30), code):
            if factor.last_used_step is not None and step <= factor.last_used_step:
                return False  # replay of an already used code
            factor.last_used_step = step
            return True
    return False


async def _rotate(db: AsyncSession, principal_session: UserSession, user: User, ip: str | None, ua: str | None) -> IssuedSession:
    revoke_session(db, principal_session, "rotated")
    return await create_session(db, user, ip=ip, user_agent=ua, mfa_verified=True)


async def mfa_confirm(db: AsyncSession, user: User, session: UserSession, code: str, ip: str | None,
                ua: str | None) -> tuple[list[str], IssuedSession]:
    repo = MfaRepository(db)
    factor = await repo.factor(user.id, lock=True)
    if factor is None or factor.confirmed_at is not None:
        raise BadRequest("No pending MFA enrolment.", code="MFA_NOT_PENDING")
    if not _check_totp(factor, code):
        raise BadRequest("Invalid MFA code.", code="INVALID_MFA_CODE")
    factor.confirmed_at = utcnow()
    await db.flush()
    codes = [f"{secrets.token_hex(4)}-{secrets.token_hex(4)}" for _ in range(10)]
    await repo.replace_recovery_codes(user.id, [hash_token(c) for c in codes])
    issued = await _rotate(db, session, user, ip, ua)
    await emit(db, "user.security_alert", {"user_id": user.id, "reason": "mfa_enabled"})
    audit.record(db, action="identity.mfa_enabled", actor_id=user.id)
    await db.commit()
    return codes, issued


async def _verify_second_factor(db: AsyncSession, user: User, code: str | None, recovery_code: str | None) -> bool:
    repo = MfaRepository(db)
    factor = await repo.factor(user.id, confirmed_only=True, lock=True)
    if factor is None:
        return False
    if code:
        return _check_totp(factor, code)
    if recovery_code:
        rc = await repo.unused_recovery_code_for_update(user.id, hash_token(recovery_code.strip()))
        if rc:
            rc.used_at = utcnow()
            return True
    return False


async def mfa_verify_login(db: AsyncSession, user: User, session: UserSession, code: str | None, recovery: str | None,
                     ip: str | None, ua: str | None) -> IssuedSession:
    if not session.mfa_required or session.mfa_verified_at is not None:
        raise BadRequest("MFA verification is not pending for this session.", code="MFA_NOT_PENDING")
    if not await _verify_second_factor(db, user, code, recovery):
        audit.record(db, action="identity.mfa_verify", outcome="FAILURE", actor_id=user.id, ip_address=ip)
        await db.commit()
        raise Unauthorized("Invalid MFA code.", code="INVALID_MFA_CODE")
    issued = await _rotate(db, session, user, ip, ua)
    audit.record(db, action="identity.mfa_verify", actor_id=user.id, ip_address=ip)
    await db.commit()
    return issued


async def step_up(db: AsyncSession, user: User, session: UserSession, code: str | None, recovery: str | None,
            ip: str | None) -> None:
    if not await _verify_second_factor(db, user, code, recovery):
        audit.record(db, action="identity.step_up", outcome="FAILURE", actor_id=user.id, ip_address=ip)
        await db.commit()
        raise Unauthorized("Invalid MFA code.", code="INVALID_MFA_CODE")
    session.step_up_at = utcnow()
    if session.mfa_verified_at is None:
        session.mfa_verified_at = utcnow()
    audit.record(db, action="identity.step_up", actor_id=user.id, ip_address=ip)
    await db.commit()


# --------------------------------------------------------------------------- roles / account admin
async def assign_role(db: AsyncSession, *, actor: User, user_id: uuid.UUID, role_name: str, remove: bool = False) -> User:
    _require_super_admin(actor)
    user = await get_user(db, user_id)
    if user.id == actor.id:
        raise Forbidden("You cannot change your own roles.", code="SELF_ROLE_CHANGE")
    if role_name == SUPER_ADMIN:
        # There is exactly one super admin, created once from the CLI; it is never granted or removed through the API.
        raise Forbidden("The super administrator role cannot be assigned or removed.", code="SUPER_ADMIN_FIXED")
    roles = RoleRepository(db)
    role = await _role(db, role_name)
    link = await roles.link(user.id, role.id)
    if remove:
        if role_name == "customer":
            raise BadRequest("The customer role cannot be removed.", code="ROLE_REQUIRED")
        if link:
            await db.delete(link)
    elif link is None:
        roles.add_link(user.id, role.id, assigned_by=actor.id)
    # Privilege change → rotate (revoke) all sessions (plan §7.3)
    await revoke_all_sessions(db, user.id, "privilege_change")
    await emit(db, "user.security_alert", {"user_id": user.id, "reason": "roles_changed"})
    audit.record(db, action="identity.role_removed" if remove else "identity.role_assigned", actor_id=actor.id,
                 resource_type="user", resource_id=user.id, details={"role": role_name})
    await db.commit()
    await db.refresh(user)
    return user


async def create_staff_account(db: AsyncSession, *, actor: User, email: str, full_name: str, roles: list[str],
                               temporary_password: str | None, ip: str | None) -> tuple[User, bool, bool]:
    """Create a staff member (or promote an existing account) with the given roles.

    New accounts get either the temporary password the admin chose or an unusable random one, and a set-your-password
    link by email either way, which also proves the address belongs to them. Staff must still enrol MFA before the
    console opens for them. Returns (user, created, invite_sent)."""
    _require_super_admin(actor)
    roles = sorted(set(roles))
    if not roles or any(r in (SUPER_ADMIN, "customer") for r in roles):
        raise BadRequest("Choose at least one staff role.", code="INVALID_ROLES")
    email = normalise_email(email)
    users = UserRepository(db)
    existing = await users.by_email(email)
    if existing is not None:
        if existing.id == actor.id:
            raise Forbidden("You cannot change your own roles.", code="SELF_ROLE_CHANGE")
        if existing.status == UserStatus.DELETED:
            raise Conflict("That account was erased and cannot be reused.", code="ACCOUNT_ERASED")
        user, created = existing, False
    else:
        if temporary_password:
            problems = password_problems(temporary_password, email)
            if problems:
                raise ValidationFailed("Password does not meet requirements.", code="WEAK_PASSWORD", details=problems)
        password = temporary_password or secrets.token_urlsafe(32)
        user = User(email=email, password_hash=await hash_password_async(password), full_name=full_name.strip(),
                    status=UserStatus.ACTIVE, verified_at=utcnow(), password_changed_at=utcnow())
        try:
            await users.add_and_flush(user)
        except IntegrityError as exc:
            await db.rollback()
            raise Conflict("An account with that email was just created. Try again.", code="EMAIL_TAKEN") from exc
        created = True
    role_repo = RoleRepository(db)
    names = ["customer", *roles] if created else roles
    added: list[str] = []
    for name in names:
        role = await _role(db, name)
        if await role_repo.link(user.id, role.id) is None:
            role_repo.add_link(user.id, role.id, assigned_by=actor.id)
            if name != "customer":
                added.append(name)
    invite_sent = False
    if created:
        await _issue_reset(db, user, invite_by=actor.full_name or "An administrator")
        invite_sent = True
    elif added:
        await revoke_all_sessions(db, user.id, "privilege_change")
        await emit(db, "user.security_alert", {"user_id": user.id, "reason": "roles_changed"})
    audit.record(db, action="identity.staff_created" if created else "identity.role_assigned", actor_id=actor.id,
                 resource_type="user", resource_id=user.id, ip_address=ip,
                 details={"roles": added, "temporary_password": bool(temporary_password) if created else None})
    await db.commit()
    await db.refresh(user)
    return user, created, invite_sent


async def set_account_status(db: AsyncSession, *, actor: User, user_id: uuid.UUID, status: str, reason: str | None) -> User:
    if status not in (UserStatus.ACTIVE, UserStatus.SUSPENDED):
        raise BadRequest("Unsupported status.", code="INVALID_STATUS")
    user = await get_user(db, user_id)
    if user.id == actor.id:
        raise Forbidden("You cannot change your own account status.", code="SELF_STATUS_CHANGE")
    _guard_super_admin(actor, user)
    if status == UserStatus.ACTIVE and user.verified_at is None:
        status = UserStatus.PENDING_VERIFICATION
    user.status = status
    if status == UserStatus.SUSPENDED:
        await revoke_all_sessions(db, user.id, "suspended")
    audit.record(db, action="identity.account_status", actor_id=actor.id, resource_type="user", resource_id=user.id,
                 details={"status": status, "reason": reason})
    await db.commit()
    return user


async def create_user_with_roles(db: AsyncSession, *, email: str, password: str, roles: list[str], verified: bool = True,
                           full_name: str | None = None) -> User:
    """Operational helper (CLI bootstrap / tests). Not exposed over HTTP."""
    user = User(email=normalise_email(email), password_hash=await hash_password_async(password), full_name=full_name,
                status=UserStatus.ACTIVE if verified else UserStatus.PENDING_VERIFICATION,
                verified_at=utcnow() if verified else None, password_changed_at=utcnow())
    await UserRepository(db).add_and_flush(user)
    role_repo = RoleRepository(db)
    for name in {"customer", *roles}:
        role_repo.add_link(user.id, (await _role(db, name)).id)
    await db.commit()
    await db.refresh(user)
    return user


# --------------------------------------------------------------------------- account support (administration)
async def _target(db: AsyncSession, actor: User, user_id: uuid.UUID, action: str) -> User:
    user = await get_user(db, user_id)
    if user.id == actor.id:
        raise Forbidden(f"You cannot {action} your own account here.", code="SELF_ACTION")
    _guard_super_admin(actor, user)
    return user


async def admin_unlock(db: AsyncSession, actor: User, user_id: uuid.UUID) -> User:
    """Clear a brute-force lockout (after confirming the customer's identity out of band)."""
    user = await _target(db, actor, user_id, "unlock")
    user.failed_login_count, user.locked_until = 0, None
    audit.record(db, action="identity.account_unlocked", actor_id=actor.id, resource_type="user", resource_id=user.id)
    await db.commit()
    return user


async def admin_reset_mfa(db: AsyncSession, actor: User, user_id: uuid.UUID, reason: str) -> User:
    """Lost authenticator: remove the factor and recovery codes and sign the user out everywhere. A privileged user
    must enrol a new factor before they can act again; the user is alerted by e-mail."""
    user = await _target(db, actor, user_id, "reset MFA for")
    await MfaRepository(db).delete_for_user(user.id)
    await db.execute(delete(GoogleIdentity).where(GoogleIdentity.user_id == user.id))
    await revoke_all_sessions(db, user.id, "mfa_reset")
    await emit(db, "user.security_alert", {"user_id": user.id, "reason": "mfa_reset_by_staff"})
    audit.record(db, action="identity.mfa_reset", actor_id=actor.id, resource_type="user", resource_id=user.id,
                 details={"reason": reason})
    await db.commit()
    return user


async def admin_send_password_reset(db: AsyncSession, actor: User, user_id: uuid.UUID) -> None:
    """E-mail the user a reset link. Staff never see or set the password."""
    user = await _target(db, actor, user_id, "reset the password of")
    if user.status == UserStatus.DELETED:
        raise Conflict("The account has been erased.", code="ACCOUNT_DELETED")
    await _issue_reset(db, user)
    audit.record(db, action="identity.password_reset_sent_by_staff", actor_id=actor.id, resource_type="user",
                 resource_id=user.id)
    await db.commit()


async def admin_resend_verification(db: AsyncSession, actor: User, user_id: uuid.UUID) -> None:
    user = await get_user(db, user_id)
    if user.verified_at is not None:
        raise Conflict("The e-mail address is already verified.", code="ALREADY_VERIFIED")
    await OneTimeTokenRepository(db, VerificationToken).invalidate_open(user.id, utcnow())
    await _issue_verification(db, user)
    audit.record(db, action="identity.verification_resent_by_staff", actor_id=actor.id, resource_type="user",
                 resource_id=user.id)
    await db.commit()


async def anonymise_user(db: AsyncSession, actor: User, user_id: uuid.UUID, reason: str) -> User:
    """Erasure (NDPA right to deletion). Personal data on the account is removed irreversibly; the row is kept as a
    tombstone so orders, payments and receipts (statutory financial records) keep their integrity. Staff accounts
    must lose their privileged roles first, so an administrator can never be erased by mistake. Caller commits."""
    user = await _target(db, actor, user_id, "erase")
    if _is_privileged(user):
        raise Conflict("Remove the account's staff roles before erasing it.", code="PRIVILEGED_ACCOUNT")
    if user.status == UserStatus.DELETED:
        raise Conflict("The account has already been erased.", code="ACCOUNT_DELETED")
    user.email = f"deleted-{user.id.hex}@deleted.invalid"
    user.full_name = user.phone = user.region = user.state_of_origin = None
    user.password_hash = await hash_password_async(generate_token())  # unusable: nobody knows it
    user.status, user.failed_login_count, user.locked_until = UserStatus.DELETED, 0, None
    await MfaRepository(db).delete_for_user(user.id)
    for model in (VerificationToken, ResetToken):
        await OneTimeTokenRepository(db, model).invalidate_open(user.id, utcnow())
    await revoke_all_sessions(db, user.id, "account_erased")
    audit.record(db, action="identity.account_erased", actor_id=actor.id, resource_type="user", resource_id=user.id,
                 details={"reason": reason})
    return user


async def user_has_permission(db: AsyncSession, user_id: uuid.UUID, permission: str) -> bool:
    user = await UserRepository(db).get(user_id)
    return bool(user and user.status == UserStatus.ACTIVE
                and any(p.code == permission for r in user.roles for p in r.permissions))
