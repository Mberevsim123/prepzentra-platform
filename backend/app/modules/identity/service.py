import hmac
import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pyotp
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session as DBSession

from app.core.config import Settings
from app.core.security import hash_password, hash_token, new_token, verify_password
from app.integrations.email.sender import send_token
from app.modules.identity import repository as repo
from app.modules.identity import schemas
from app.modules.identity.errors import IdentityError
from app.modules.identity.models import (
    AuditEvent,
    MFASecret,
    ResetToken,
    Session,
    User,
    UserRole,
    VerificationToken,
)
from app.modules.identity.policies import require_permission


@dataclass(frozen=True)
class RequestContext:
    request_id: str
    session_token: str = ""
    csrf_token: str = ""
    unsafe: bool = False


def now() -> datetime:
    return datetime.now(UTC)


def audit(
    db: DBSession,
    context: RequestContext,
    action: str,
    user_id=None,
    target: str = "identity",
    outcome: str = "success",
) -> None:
    repo.add(
        db,
        AuditEvent(
            actor_id=user_id,
            action=action,
            target=target,
            outcome=outcome,
            request_id=context.request_id,
        ),
    )


def new_session(db: DBSession, user: User, mfa: bool = False) -> tuple[str, str]:
    token, csrf = new_token(), new_token()
    session = Session(
        user_id=user.id,
        token_hash=hash_token(token),
        csrf_hash=hash_token(csrf),
        expires_at=now() + timedelta(hours=12),
        mfa_verified=mfa,
    )
    repo.add(db, session)
    return token, csrf


def current_session(context: RequestContext, db: DBSession) -> tuple[Session, User]:
    token = context.session_token
    session = repo.session_by_hash(db, hash_token(token)) if token else None
    if not session or session.revoked_at or session.expires_at <= now():
        raise IdentityError(401, "Authentication required")
    user = repo.user_by_id(db, session.user_id)
    if not user or user.status != "active":
        raise IdentityError(401, "Authentication required")
    if context.unsafe:
        csrf = context.csrf_token
        if not csrf or not hmac.compare_digest(hash_token(csrf), session.csrf_hash):
            raise IdentityError(403, "Invalid CSRF token")
    return session, user


def cipher() -> Fernet:
    try:
        return Fernet(Settings().mfa_encryption_key.encode())
    except (ValueError, TypeError):
        raise IdentityError(503, "MFA is unavailable") from None


def consume_otp(db: DBSession, user_id, otp: str | None) -> bool:
    row = repo.mfa_by_user(db, user_id, lock=True)
    if not row or not row.enabled_at or not otp:
        return False
    try:
        secret = cipher().decrypt(row.encrypted_secret.encode()).decode()
    except InvalidToken:
        return False
    counter = int(time.time()) // 30
    for candidate in (counter - 1, counter, counter + 1):
        if (row.last_counter is None or candidate > row.last_counter) and hmac.compare_digest(
            pyotp.TOTP(secret).at(candidate * 30), otp
        ):
            row.last_counter = candidate
            return True
    return False


log = logging.getLogger(__name__)
_dummy_hash = hash_password("not-an-account-placeholder")


def email_key(value: str) -> str:
    return value.strip().lower()


def send(address: str, purpose: str, token: str) -> None:
    try:
        send_token(address, purpose, token)
    except Exception:
        # Do not log addresses, tokens, provider responses or SMTP credentials.
        log.error("Identity email delivery failed")


def issue_token(db: DBSession, user: User, kind, lifetime: int) -> str:
    token = new_token()
    repo.invalidate_tokens(db, kind, user.id, now())
    repo.add(
        db,
        kind(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=now() + timedelta(minutes=lifetime),
        ),
    )
    return token


def token_row(db: DBSession, kind, value: str):
    row = repo.token_by_hash_for_update(db, kind, hash_token(value))
    if not row or row.used_at or row.expires_at <= now():
        raise IdentityError(400, "Invalid or expired token")
    return row


def register(body: schemas.Register, context: RequestContext, db: DBSession):
    address = email_key(str(body.email))
    if repo.user_by_email(db, address) is None:
        user = User(
            email=address,
            password_hash=hash_password(body.password),
            phone_number=body.phone_number,
            region=body.region,
            state_of_origin=body.state_of_origin,
        )
        try:
            repo.add(db, user)
            repo.flush(db)
            token = issue_token(db, user, VerificationToken, 60)
            audit(db, context, "register", user.id)
            repo.commit(db)
        except IntegrityError:
            repo.rollback(db)
        else:
            send(address, "email verification", token)
    return {"message": "If eligible, instructions will be sent."}


def verification_request(body: schemas.EmailRequest, db: DBSession):
    user = repo.user_by_email(db, email_key(str(body.email)))
    if user and user.status == "active" and not user.verified_at:
        token = issue_token(db, user, VerificationToken, 60)
        repo.commit(db)
        send(user.email, "email verification", token)
    return {"message": "If eligible, instructions will be sent."}


def verify_email(body: schemas.TokenRequest, context: RequestContext, db: DBSession):
    row = token_row(db, VerificationToken, body.token)
    user = repo.user_by_id(db, row.user_id)
    if not user or user.status != "active":
        raise IdentityError(400, "Invalid or expired token")
    row.used_at = now()
    user.verified_at = user.verified_at or now()
    audit(db, context, "verify_email", user.id)
    repo.commit(db)
    return {"message": "Email verified"}


def login(body: schemas.Login, context: RequestContext, db: DBSession):
    # Serialize authentication with password reset before validating credentials.
    user = repo.user_by_email(db, email_key(str(body.email)), lock=True)
    valid = verify_password(body.password, user.password_hash if user else _dummy_hash)
    if not valid or not user or user.status != "active" or not user.verified_at:
        audit(db, context, "login", outcome="denied")
        repo.commit(db)
        raise IdentityError(401, "Invalid credentials")
    mfa = repo.mfa_by_user(db, user.id)
    privileged = repo.is_privileged(db, user.id)
    if privileged and (not mfa or not mfa.enabled_at):
        raise IdentityError(403, "MFA enrollment required")
    checked = False
    if mfa and mfa.enabled_at:
        checked = consume_otp(db, user.id, body.otp)
        if not checked:
            repo.rollback(db)
            raise IdentityError(401, "Invalid credentials")
    old = context.session_token
    if old:
        repo.revoke_session_by_hash(db, hash_token(old), now())
    credentials = new_session(db, user, checked)
    audit(db, context, "login", user.id)
    repo.commit(db)
    return {"message": "Signed in"}, credentials


def logout(context: RequestContext, db: DBSession):
    session, user = current_session(context, db)
    session.revoked_at = now()
    audit(db, context, "logout", user.id)
    repo.commit(db)
    return {"message": "Signed out"}


def request_reset(body: schemas.EmailRequest, db: DBSession):
    user = repo.user_by_email(db, email_key(str(body.email)))
    if user and user.status == "active" and user.verified_at:
        token = issue_token(db, user, ResetToken, 30)
        repo.commit(db)
        send(user.email, "password reset", token)
    return {"message": "If eligible, instructions will be sent."}


def reset(body: schemas.ResetRequest, context: RequestContext, db: DBSession):
    row = token_row(db, ResetToken, body.token)
    user = repo.user_by_id(db, row.user_id, lock=True)
    if not user or user.status != "active":
        raise IdentityError(400, "Invalid or expired token")
    user.password_hash = hash_password(body.password)
    row.used_at = now()
    repo.invalidate_tokens(db, ResetToken, user.id, now())
    repo.revoke_user_sessions(db, user.id, now())
    audit(db, context, "password_reset", user.id)
    repo.commit(db)
    return {"message": "Password reset"}


def me(context: RequestContext, db: DBSession):
    _, user = current_session(context, db)
    return {
        "id": str(user.id),
        "email": user.email,
        "phone_number": user.phone_number,
        "region": user.region,
        "state_of_origin": user.state_of_origin,
    }


def update_me(body: schemas.ProfileUpdate, context: RequestContext, db: DBSession):
    _, user = current_session(context, db)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(user, key, value)
    audit(db, context, "profile_update", user.id)
    repo.commit(db)
    return {"message": "Profile updated"}


def enroll_mfa(context: RequestContext, db: DBSession):
    _, user = current_session(context, db)
    existing = repo.mfa_by_user(db, user.id)
    if existing and existing.enabled_at:
        raise IdentityError(409, "MFA already enabled")
    secret = pyotp.random_base32()
    encrypted = cipher().encrypt(secret.encode()).decode()
    if existing:
        existing.encrypted_secret = encrypted
    else:
        repo.add(db, MFASecret(user_id=user.id, encrypted_secret=encrypted))
    audit(db, context, "mfa_enrollment_started", user.id)
    repo.commit(db)
    return {
        "secret": secret,
        "provisioning_uri": pyotp.TOTP(secret).provisioning_uri(
            name=user.email, issuer_name="PrepZentra"
        ),
    }


def confirm_mfa(body: schemas.OTPRequest, context: RequestContext, db: DBSession):
    _, user = current_session(context, db)
    row = repo.mfa_by_user(db, user.id, lock=True)
    if not row or row.enabled_at:
        raise IdentityError(409, "No pending enrollment")
    secret = cipher().decrypt(row.encrypted_secret.encode()).decode()
    if not pyotp.TOTP(secret).verify(body.otp):
        raise IdentityError(400, "Invalid verification code")
    row.enabled_at = now()
    # Confirmation code cannot also be used to log in.
    import time

    row.last_counter = int(time.time()) // 30
    repo.revoke_user_sessions(db, user.id, now())
    credentials = new_session(db, user, True)
    audit(db, context, "mfa_enabled", user.id)
    repo.commit(db)
    return {"message": "MFA enabled"}, credentials


def assign_role(
    user_id: uuid.UUID, body: schemas.RoleChange, context: RequestContext, db: DBSession
):
    session, actor = current_session(context, db)
    require_permission(db, session, "identity.manage_roles")
    target = repo.user_by_id(db, user_id)
    role = repo.role_by_name(db, body.role)
    if not target or not role:
        raise IdentityError(404, "Not found")
    mfa = repo.mfa_by_user(db, user_id)
    if role.name != "customer" and (not mfa or not mfa.enabled_at):
        raise IdentityError(409, "User must enroll in MFA first")
    if not repo.user_role(db, user_id, role.id):
        repo.add(db, UserRole(user_id=user_id, role_id=role.id))
        repo.revoke_user_sessions(db, user_id, now())
    audit(db, context, "role_assigned", actor.id, target=str(user_id))
    repo.commit(db)
    return {"message": "Role assigned"}


def remove_role(user_id: uuid.UUID, role_name: str, context: RequestContext, db: DBSession):
    session, actor = current_session(context, db)
    require_permission(db, session, "identity.manage_roles")
    role = repo.role_by_name(db, role_name)
    link = repo.user_role(db, user_id, role.id) if role else None
    if not link:
        raise IdentityError(404, "Not found")
    repo.delete(db, link)
    repo.revoke_user_sessions(db, user_id, now())
    audit(db, context, "role_removed", actor.id, target=str(user_id))
    repo.commit(db)
    return {"message": "Role removed"}
