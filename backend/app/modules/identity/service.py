"""Identity business logic: registration, verification, sessions, password recovery, MFA, roles, profiles."""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import pyotp
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import BadRequest, Conflict, Forbidden, NotFound, Unauthorized, ValidationFailed
from app.core.logging import get_logger
from app.core.schemas import PageParams
from app.core.security import (
    encrypt_field,
    generate_token,
    hash_password,
    hash_token,
    password_needs_rehash,
    password_problems,
    verify_password,
)
from app.core.time import utcnow
from app.events.outbox import emit
from app.modules.audit import service as audit
from app.modules.identity.models import ResetToken, Role, User, UserStatus, VerificationToken
from app.modules.identity.models import Session as UserSession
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


def get_user_by_email(db: Session, email: str) -> User | None:
    return UserRepository(db).by_email(normalise_email(email))


def get_user(db: Session, user_id: uuid.UUID) -> User:
    user = UserRepository(db).get(user_id)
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


def get_contact(db: Session, user_id: uuid.UUID) -> Contact | None:
    user = UserRepository(db).get(user_id)
    return Contact(user.id, user.email, user.full_name, user.verified_at is not None) if user else None


def _role(db: Session, name: str) -> Role:
    role = RoleRepository(db).by_name(name)
    if role is None:
        raise NotFound(f"Role '{name}' does not exist.", code="ROLE_NOT_FOUND")
    return role


# --------------------------------------------------------------------------- registration / verification
def register(db: Session, *, email: str, password: str, full_name: str | None, phone: str | None, ip: str | None,
             region: str | None = None, state_of_origin: str | None = None) -> None:
    email = normalise_email(email)
    problems = password_problems(password, email)
    if problems:
        raise ValidationFailed("Password does not meet requirements.", code="WEAK_PASSWORD", details=problems)
    users = UserRepository(db)
    password_hash = hash_password(password)  # computed on every path so timing does not reveal existing accounts
    existing = users.by_email(email)
    if existing is not None:
        # Anti-enumeration: identical response; the owner is notified instead.
        emit(db, "user.security_alert", {"user_id": existing.id, "reason": "registration_attempt_existing_account"})
        audit.record(db, action="identity.register", outcome="DUPLICATE", actor_id=existing.id, ip_address=ip)
        db.commit()
        return
    user = User(email=email, password_hash=password_hash, full_name=full_name, phone=phone, region=region,
                state_of_origin=state_of_origin, password_changed_at=utcnow())
    try:
        users.add_and_flush(user)
    except IntegrityError:
        db.rollback()  # concurrent registration of the same address: same neutral response
        return
    RoleRepository(db).add_link(user.id, _role(db, "customer").id)
    _issue_verification(db, user)
    from app.modules.operations.service import record_consent

    record_consent(db, user_id=user.id, purpose="terms_and_privacy", granted=True, ip=ip)
    audit.record(db, action="identity.register", actor_id=user.id, resource_type="user", resource_id=user.id, ip_address=ip)
    db.commit()


def _issue_verification(db: Session, user: User) -> None:
    token = generate_token()
    OneTimeTokenRepository(db, VerificationToken).add(
        user.id, hash_token(token), utcnow() + timedelta(hours=settings.VERIFICATION_TOKEN_HOURS))
    emit(db, "user.registered", {"user_id": user.id, "token_enc": encrypt_field(token, "outbox.token")})


def resend_verification(db: Session, email: str) -> None:
    user = get_user_by_email(db, email)
    if user is None or user.verified_at is not None:
        return
    OneTimeTokenRepository(db, VerificationToken).invalidate_open(user.id, utcnow())
    _issue_verification(db, user)
    db.commit()


def verify_email(db: Session, token: str) -> None:
    vt = OneTimeTokenRepository(db, VerificationToken).by_hash_for_update(hash_token(token))
    if vt is None or vt.used_at is not None or vt.expires_at < utcnow():
        raise BadRequest("Verification link is invalid or has expired.", code="INVALID_TOKEN")
    user = UserRepository(db).get(vt.user_id)
    vt.used_at = utcnow()
    if user.verified_at is None:
        user.verified_at = utcnow()
    if user.status == UserStatus.PENDING_VERIFICATION:
        user.status = UserStatus.ACTIVE
    emit(db, "user.email_verified", {"user_id": user.id}, dedupe_key=f"user.email_verified:{user.id}")
    audit.record(db, action="identity.verify_email", actor_id=user.id, resource_type="user", resource_id=user.id)
    db.commit()


# --------------------------------------------------------------------------- sessions
@dataclass
class IssuedSession:
    session: UserSession
    token: str


def _is_privileged(user: User) -> bool:
    return any(r.is_privileged for r in user.roles)


def session_is_live(s: UserSession) -> bool:
    now = utcnow()
    if s.revoked_at is not None or s.expires_at <= now:
        return False
    idle = settings.PRIVILEGED_SESSION_IDLE_MINUTES if s.privileged else settings.SESSION_IDLE_MINUTES
    return s.last_seen_at + timedelta(minutes=idle) > now


def resolve_session(db: Session, token: str) -> tuple[UserSession, User] | None:
    """Authenticate an opaque session token: live session + usable account, else None."""
    s = SessionRepository(db).by_token_hash(hash_token(token))
    if s is None or not session_is_live(s):
        return None
    user = UserRepository(db).get(s.user_id)
    if user is None or user.status in (UserStatus.SUSPENDED, UserStatus.DELETED):
        return None
    now = utcnow()
    if (now - s.last_seen_at).total_seconds() > 60:
        s.last_seen_at = now
        db.commit()
    return s, user


def create_session(db: Session, user: User, *, ip: str | None, user_agent: str | None,
                   mfa_verified: bool = False) -> IssuedSession:
    privileged = _is_privileged(user)
    factor = MfaRepository(db).factor(user.id, confirmed_only=True)
    hours = settings.PRIVILEGED_SESSION_ABSOLUTE_HOURS if privileged else settings.SESSION_ABSOLUTE_HOURS
    now = utcnow()
    token = generate_token()
    s = UserSession(
        user_id=user.id, token_hash=hash_token(token), created_at=now, last_seen_at=now,
        expires_at=now + timedelta(hours=hours), privileged=privileged, mfa_required=factor is not None,
        mfa_verified_at=now if mfa_verified else None, step_up_at=now if mfa_verified else None,
        ip_address=ip, user_agent=(user_agent or "")[:300] or None,
    )
    SessionRepository(db).add_and_flush(s)
    return IssuedSession(session=s, token=token)


def revoke_session(db: Session, session: UserSession, reason: str) -> None:
    if session.revoked_at is None:
        session.revoked_at = utcnow()
        session.revoke_reason = reason


def revoke_all_sessions(db: Session, user_id: uuid.UUID, reason: str, *, except_id: uuid.UUID | None = None) -> int:
    return SessionRepository(db).revoke_all(user_id, reason, utcnow(), except_id)


def login(db: Session, *, email: str, password: str, ip: str | None, user_agent: str | None) -> IssuedSession:
    users = UserRepository(db)
    user = users.by_email(normalise_email(email))
    now = utcnow()
    generic = Unauthorized("Invalid email or password.", code="INVALID_CREDENTIALS")
    if user is None:
        verify_password(None, password)  # equalise timing
        audit.record(db, action="identity.login", outcome="FAILURE", details={"reason": "unknown_account"}, ip_address=ip)
        db.commit()
        raise generic
    if user.locked_until and user.locked_until > now:
        audit.record(db, action="identity.login", outcome="LOCKED", actor_id=user.id, ip_address=ip)
        db.commit()
        raise Unauthorized("Account temporarily locked. Try again later or reset your password.", code="ACCOUNT_LOCKED")
    if not verify_password(user.password_hash, password):
        if users.increment_failed_logins(user.id) >= MAX_FAILED_LOGINS:
            users.lock(user.id, now + timedelta(minutes=LOCKOUT_MINUTES))
            emit(db, "user.security_alert", {"user_id": user.id, "reason": "account_locked"})
        audit.record(db, action="identity.login", outcome="FAILURE", actor_id=user.id, ip_address=ip)
        db.commit()
        raise generic
    if user.status in (UserStatus.SUSPENDED, UserStatus.DELETED):
        audit.record(db, action="identity.login", outcome="DENIED", actor_id=user.id, details={"status": user.status},
                     ip_address=ip)
        db.commit()
        raise Forbidden("This account is not available.", code="ACCOUNT_SUSPENDED")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    issued = create_session(db, user, ip=ip, user_agent=user_agent)
    audit.record(db, action="identity.login", actor_id=user.id, resource_type="session", resource_id=issued.session.id,
                 details={"mfa_required": issued.session.mfa_required}, ip_address=ip)
    db.commit()
    return issued


def logout(db: Session, session: UserSession) -> None:
    revoke_session(db, session, "logout")
    audit.record(db, action="identity.logout", actor_id=session.user_id, resource_type="session", resource_id=session.id)
    db.commit()


def list_live_sessions(db: Session, user_id: uuid.UUID, current_id: uuid.UUID) -> list[SessionOut]:
    out = []
    for s in SessionRepository(db).unrevoked_for_user(user_id):
        if session_is_live(s):
            o = SessionOut.model_validate(s)
            o.current = s.id == current_id
            out.append(o)
    return out


def revoke_own_session(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    s = SessionRepository(db).get(session_id)
    if s is None or s.user_id != user_id:
        raise NotFound("Session not found.")  # no cross-account existence leak
    revoke_session(db, s, "user_revoked")
    audit.record(db, action="identity.session_revoked", actor_id=user_id, resource_type="session", resource_id=s.id)
    db.commit()


def revoke_other_sessions(db: Session, user_id: uuid.UUID, current_id: uuid.UUID) -> int:
    n = revoke_all_sessions(db, user_id, "user_revoked_others", except_id=current_id)
    audit.record(db, action="identity.sessions_revoked", actor_id=user_id, details={"count": n})
    db.commit()
    return n


def admin_revoke_sessions(db: Session, actor_id: uuid.UUID, user_id: uuid.UUID) -> int:
    get_user(db, user_id)
    n = revoke_all_sessions(db, user_id, "admin_revoked")
    audit.record(db, action="identity.admin_sessions_revoked", actor_id=actor_id, resource_type="user",
                 resource_id=user_id, details={"count": n})
    db.commit()
    return n


# --------------------------------------------------------------------------- profile
def update_profile(db: Session, user: User, changes: dict[str, Any]) -> User:
    unknown = set(changes) - set(PROFILE_FIELDS)
    if unknown:  # defence in depth behind the StrictModel allow-list
        raise BadRequest("Unsupported profile fields.", details=sorted(unknown))
    for k, v in changes.items():
        setattr(user, k, v)
    audit.record(db, action="identity.profile_update", actor_id=user.id, details={"fields": sorted(changes)})
    db.commit()
    return user


def users_out(db: Session, users: Sequence[User]) -> list[UserOut]:
    """Serialise users with one extra query for the whole batch (roles are selectin-loaded)."""
    mfa = MfaRepository(db).enabled_user_ids(u.id for u in users)
    return [UserOut(id=u.id, email=u.email, full_name=u.full_name, phone=u.phone, region=u.region,
                    state_of_origin=u.state_of_origin, status=u.status, verified_at=u.verified_at,
                    created_at=u.created_at, roles=[r.name for r in u.roles], mfa_enabled=u.id in mfa)
            for u in users]


def user_out(db: Session, user: User) -> UserOut:
    return users_out(db, [user])[0]


def list_users(db: Session, params: PageParams, *, q: str | None, role: str | None, status: str | None,
               sort: str | None = None) -> dict[str, Any]:
    from app.core.pagination import apply_sort

    repo = UserRepository(db)
    stmt = repo.search_stmt(q=q, role=role, status=status)
    stmt = apply_sort(stmt, sort, {"created_at": User.created_at, "email": User.email}, User.created_at.desc())
    return repo.page(stmt, params, lambda rows: users_out(db, rows))


def list_roles(db: Session) -> list[RoleOut]:
    return [RoleOut(name=r.name, description=r.description, permissions=sorted(p.code for p in r.permissions))
            for r in RoleRepository(db).all_ordered()]


# --------------------------------------------------------------------------- password recovery
def request_password_reset(db: Session, email: str, ip: str | None) -> None:
    user = get_user_by_email(db, email)
    if user is None or user.status == UserStatus.DELETED:
        return
    _issue_reset(db, user)
    audit.record(db, action="identity.password_reset_request", actor_id=user.id, ip_address=ip)
    db.commit()


def _issue_reset(db: Session, user: User) -> None:
    tokens = OneTimeTokenRepository(db, ResetToken)
    tokens.invalidate_open(user.id, utcnow())
    token = generate_token()
    tokens.add(user.id, hash_token(token), utcnow() + timedelta(minutes=settings.RESET_TOKEN_MINUTES))
    emit(db, "user.password_reset_requested", {"user_id": user.id, "token_enc": encrypt_field(token, "outbox.token")})


def reset_password(db: Session, token: str, new_password: str, ip: str | None) -> None:
    rt = OneTimeTokenRepository(db, ResetToken).by_hash_for_update(hash_token(token))
    if rt is None or rt.used_at is not None or rt.expires_at < utcnow():
        raise BadRequest("Reset link is invalid or has expired.", code="INVALID_TOKEN")
    user = UserRepository(db).get(rt.user_id)
    problems = password_problems(new_password, user.email)
    if problems:
        raise ValidationFailed("Password does not meet requirements.", code="WEAK_PASSWORD", details=problems)
    rt.used_at = utcnow()
    _set_password(db, user, new_password)
    user.locked_until = None
    user.failed_login_count = 0
    revoke_all_sessions(db, user.id, "password_reset")
    audit.record(db, action="identity.password_reset", actor_id=user.id, ip_address=ip)
    db.commit()


def _set_password(db: Session, user: User, new_password: str) -> None:
    user.password_hash = hash_password(new_password)
    user.password_changed_at = utcnow()
    emit(db, "user.password_changed", {"user_id": user.id})


def change_password(db: Session, user: User, session: UserSession, current: str, new: str) -> None:
    if not verify_password(user.password_hash, current):
        audit.record(db, action="identity.password_change", outcome="FAILURE", actor_id=user.id)
        db.commit()
        raise Unauthorized("Current password is incorrect.", code="INVALID_CREDENTIALS")
    problems = password_problems(new, user.email)
    if problems:
        raise ValidationFailed("Password does not meet requirements.", code="WEAK_PASSWORD", details=problems)
    _set_password(db, user, new)
    revoke_all_sessions(db, user.id, "password_changed", except_id=session.id)
    audit.record(db, action="identity.password_change", actor_id=user.id)
    db.commit()


def purge_expired_tokens(db: Session, older_than_days: int = 30) -> int:
    cutoff = utcnow() - timedelta(days=older_than_days)
    n = OneTimeTokenRepository(db, VerificationToken).purge_expired(cutoff)
    n += OneTimeTokenRepository(db, ResetToken).purge_expired(cutoff)
    n += SessionRepository(db).purge_expired(cutoff)
    db.commit()
    return n


# --------------------------------------------------------------------------- MFA (TOTP)
def _totp(secret: str) -> pyotp.TOTP:
    return pyotp.TOTP(secret, issuer=settings.APP_NAME)


def mfa_enabled(db: Session, user_id: uuid.UUID) -> bool:
    return MfaRepository(db).factor(user_id, confirmed_only=True) is not None


def mfa_enroll(db: Session, user: User) -> tuple[str, str]:
    repo = MfaRepository(db)
    factor = repo.factor(user.id)
    if factor and factor.confirmed_at:
        raise Conflict("MFA is already enabled.", code="MFA_ALREADY_ENABLED")
    secret = pyotp.random_base32()
    if factor is None:
        from app.modules.identity.models import MfaFactor

        repo.add(MfaFactor(user_id=user.id, totp_secret=secret))
    else:
        factor.totp_secret = secret
    db.commit()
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


def _rotate(db: Session, principal_session: UserSession, user: User, ip: str | None, ua: str | None) -> IssuedSession:
    revoke_session(db, principal_session, "rotated")
    return create_session(db, user, ip=ip, user_agent=ua, mfa_verified=True)


def mfa_confirm(db: Session, user: User, session: UserSession, code: str, ip: str | None,
                ua: str | None) -> tuple[list[str], IssuedSession]:
    repo = MfaRepository(db)
    factor = repo.factor(user.id, lock=True)
    if factor is None or factor.confirmed_at is not None:
        raise BadRequest("No pending MFA enrolment.", code="MFA_NOT_PENDING")
    if not _check_totp(factor, code):
        raise BadRequest("Invalid MFA code.", code="INVALID_MFA_CODE")
    factor.confirmed_at = utcnow()
    db.flush()
    codes = [f"{secrets.token_hex(4)}-{secrets.token_hex(4)}" for _ in range(10)]
    repo.replace_recovery_codes(user.id, [hash_token(c) for c in codes])
    issued = _rotate(db, session, user, ip, ua)
    emit(db, "user.security_alert", {"user_id": user.id, "reason": "mfa_enabled"})
    audit.record(db, action="identity.mfa_enabled", actor_id=user.id)
    db.commit()
    return codes, issued


def _verify_second_factor(db: Session, user: User, code: str | None, recovery_code: str | None) -> bool:
    repo = MfaRepository(db)
    factor = repo.factor(user.id, confirmed_only=True, lock=True)
    if factor is None:
        return False
    if code:
        return _check_totp(factor, code)
    if recovery_code:
        rc = repo.unused_recovery_code_for_update(user.id, hash_token(recovery_code.strip()))
        if rc:
            rc.used_at = utcnow()
            return True
    return False


def mfa_verify_login(db: Session, user: User, session: UserSession, code: str | None, recovery: str | None,
                     ip: str | None, ua: str | None) -> IssuedSession:
    if not session.mfa_required or session.mfa_verified_at is not None:
        raise BadRequest("MFA verification is not pending for this session.", code="MFA_NOT_PENDING")
    if not _verify_second_factor(db, user, code, recovery):
        audit.record(db, action="identity.mfa_verify", outcome="FAILURE", actor_id=user.id, ip_address=ip)
        db.commit()
        raise Unauthorized("Invalid MFA code.", code="INVALID_MFA_CODE")
    issued = _rotate(db, session, user, ip, ua)
    audit.record(db, action="identity.mfa_verify", actor_id=user.id, ip_address=ip)
    db.commit()
    return issued


def step_up(db: Session, user: User, session: UserSession, code: str | None, recovery: str | None,
            ip: str | None) -> None:
    if not _verify_second_factor(db, user, code, recovery):
        audit.record(db, action="identity.step_up", outcome="FAILURE", actor_id=user.id, ip_address=ip)
        db.commit()
        raise Unauthorized("Invalid MFA code.", code="INVALID_MFA_CODE")
    session.step_up_at = utcnow()
    if session.mfa_verified_at is None:
        session.mfa_verified_at = utcnow()
    audit.record(db, action="identity.step_up", actor_id=user.id, ip_address=ip)
    db.commit()


# --------------------------------------------------------------------------- roles / account admin
def assign_role(db: Session, *, actor: User, user_id: uuid.UUID, role_name: str, remove: bool = False) -> User:
    user = get_user(db, user_id)
    if user.id == actor.id:
        raise Forbidden("You cannot change your own roles.", code="SELF_ROLE_CHANGE")
    roles = RoleRepository(db)
    role = _role(db, role_name)
    link = roles.link(user.id, role.id)
    if remove:
        if role_name == "customer":
            raise BadRequest("The customer role cannot be removed.", code="ROLE_REQUIRED")
        if link:
            db.delete(link)
    elif link is None:
        roles.add_link(user.id, role.id, assigned_by=actor.id)
    # Privilege change → rotate (revoke) all sessions (plan §7.3)
    revoke_all_sessions(db, user.id, "privilege_change")
    emit(db, "user.security_alert", {"user_id": user.id, "reason": "roles_changed"})
    audit.record(db, action="identity.role_removed" if remove else "identity.role_assigned", actor_id=actor.id,
                 resource_type="user", resource_id=user.id, details={"role": role_name})
    db.commit()
    db.refresh(user)
    return user


def set_account_status(db: Session, *, actor: User, user_id: uuid.UUID, status: str, reason: str | None) -> User:
    if status not in (UserStatus.ACTIVE, UserStatus.SUSPENDED):
        raise BadRequest("Unsupported status.", code="INVALID_STATUS")
    user = get_user(db, user_id)
    if user.id == actor.id:
        raise Forbidden("You cannot change your own account status.", code="SELF_STATUS_CHANGE")
    if status == UserStatus.ACTIVE and user.verified_at is None:
        status = UserStatus.PENDING_VERIFICATION
    user.status = status
    if status == UserStatus.SUSPENDED:
        revoke_all_sessions(db, user.id, "suspended")
    audit.record(db, action="identity.account_status", actor_id=actor.id, resource_type="user", resource_id=user.id,
                 details={"status": status, "reason": reason})
    db.commit()
    return user


def create_user_with_roles(db: Session, *, email: str, password: str, roles: list[str], verified: bool = True,
                           full_name: str | None = None) -> User:
    """Operational helper (CLI bootstrap / tests). Not exposed over HTTP."""
    user = User(email=normalise_email(email), password_hash=hash_password(password), full_name=full_name,
                status=UserStatus.ACTIVE if verified else UserStatus.PENDING_VERIFICATION,
                verified_at=utcnow() if verified else None, password_changed_at=utcnow())
    UserRepository(db).add_and_flush(user)
    role_repo = RoleRepository(db)
    for name in {"customer", *roles}:
        role_repo.add_link(user.id, _role(db, name).id)
    db.commit()
    db.refresh(user)
    return user


# --------------------------------------------------------------------------- account support (administration)
def _target(db: Session, actor: User, user_id: uuid.UUID, action: str) -> User:
    user = get_user(db, user_id)
    if user.id == actor.id:
        raise Forbidden(f"You cannot {action} your own account here.", code="SELF_ACTION")
    return user


def admin_unlock(db: Session, actor: User, user_id: uuid.UUID) -> User:
    """Clear a brute-force lockout (after confirming the customer's identity out of band)."""
    user = _target(db, actor, user_id, "unlock")
    user.failed_login_count, user.locked_until = 0, None
    audit.record(db, action="identity.account_unlocked", actor_id=actor.id, resource_type="user", resource_id=user.id)
    db.commit()
    return user


def admin_reset_mfa(db: Session, actor: User, user_id: uuid.UUID, reason: str) -> User:
    """Lost authenticator: remove the factor and recovery codes and sign the user out everywhere. A privileged user
    must enrol a new factor before they can act again; the user is alerted by e-mail."""
    user = _target(db, actor, user_id, "reset MFA for")
    MfaRepository(db).delete_for_user(user.id)
    revoke_all_sessions(db, user.id, "mfa_reset")
    emit(db, "user.security_alert", {"user_id": user.id, "reason": "mfa_reset_by_staff"})
    audit.record(db, action="identity.mfa_reset", actor_id=actor.id, resource_type="user", resource_id=user.id,
                 details={"reason": reason})
    db.commit()
    return user


def admin_send_password_reset(db: Session, actor: User, user_id: uuid.UUID) -> None:
    """E-mail the user a reset link. Staff never see or set the password."""
    user = _target(db, actor, user_id, "reset the password of")
    if user.status == UserStatus.DELETED:
        raise Conflict("The account has been erased.", code="ACCOUNT_DELETED")
    _issue_reset(db, user)
    audit.record(db, action="identity.password_reset_sent_by_staff", actor_id=actor.id, resource_type="user",
                 resource_id=user.id)
    db.commit()


def admin_resend_verification(db: Session, actor: User, user_id: uuid.UUID) -> None:
    user = get_user(db, user_id)
    if user.verified_at is not None:
        raise Conflict("The e-mail address is already verified.", code="ALREADY_VERIFIED")
    OneTimeTokenRepository(db, VerificationToken).invalidate_open(user.id, utcnow())
    _issue_verification(db, user)
    audit.record(db, action="identity.verification_resent_by_staff", actor_id=actor.id, resource_type="user",
                 resource_id=user.id)
    db.commit()


def anonymise_user(db: Session, actor: User, user_id: uuid.UUID, reason: str) -> User:
    """Erasure (NDPA right to deletion). Personal data on the account is removed irreversibly; the row is kept as a
    tombstone so orders, payments and receipts (statutory financial records) keep their integrity. Staff accounts
    must lose their privileged roles first, so an administrator can never be erased by mistake. Caller commits."""
    user = _target(db, actor, user_id, "erase")
    if _is_privileged(user):
        raise Conflict("Remove the account's staff roles before erasing it.", code="PRIVILEGED_ACCOUNT")
    if user.status == UserStatus.DELETED:
        raise Conflict("The account has already been erased.", code="ACCOUNT_DELETED")
    user.email = f"deleted-{user.id.hex}@deleted.invalid"
    user.full_name = user.phone = user.region = user.state_of_origin = None
    user.password_hash = hash_password(generate_token())  # unusable: nobody knows it
    user.status, user.failed_login_count, user.locked_until = UserStatus.DELETED, 0, None
    MfaRepository(db).delete_for_user(user.id)
    for model in (VerificationToken, ResetToken):
        OneTimeTokenRepository(db, model).invalidate_open(user.id, utcnow())
    revoke_all_sessions(db, user.id, "account_erased")
    audit.record(db, action="identity.account_erased", actor_id=actor.id, resource_type="user", resource_id=user.id,
                 details={"reason": reason})
    return user


def user_has_permission(db: Session, user_id: uuid.UUID, permission: str) -> bool:
    user = UserRepository(db).get(user_id)
    return bool(user and user.status == UserStatus.ACTIVE
                and any(p.code == permission for r in user.roles for p in r.permissions))
