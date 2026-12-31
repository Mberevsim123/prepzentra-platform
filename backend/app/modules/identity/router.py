from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.dependencies import (
    Principal,
    check_origin,
    get_principal_allow_mfa_pending,
    require_principal,
)
from app.core.exceptions import BadRequest
from app.core.rate_limit import client_ip, hit, rate_limit
from app.core.schemas import Message
from app.core.security import csrf_token_for
from app.modules.identity import service
from app.modules.identity.schemas import (
    CsrfOut,
    EmailIn,
    LoginIn,
    LoginOut,
    MfaCodeIn,
    MfaConfirmOut,
    MfaEnrollOut,
    PasswordChangeIn,
    PasswordResetIn,
    ProfileUpdateIn,
    RegisterIn,
    SessionOut,
    TokenIn,
    UserOut,
)

# Limits by address are generous: a school or a mobile network puts many candidates behind one address. The strict
# limits are the ones by email or account, and the account lock after repeated wrong passwords.
router = APIRouter(tags=["identity"])


def _set_session_cookie(response: Response, issued: service.IssuedSession) -> None:
    max_age = int((issued.session.expires_at - issued.session.created_at).total_seconds())
    response.set_cookie(
        settings.SESSION_COOKIE_NAME,
        issued.token,
        max_age=max_age,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite=settings.COOKIE_SAMESITE,
        domain=settings.COOKIE_DOMAIN,
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(settings.SESSION_COOKIE_NAME, path="/", domain=settings.COOKIE_DOMAIN)


def _ua(request: Request) -> str | None:
    return request.headers.get("user-agent")


@router.post("/auth/register", status_code=status.HTTP_201_CREATED, response_model=Message,
             dependencies=[Depends(rate_limit("register", 60, 3600))])
async def register(body: RegisterIn, request: Request, db: AsyncSession = Depends(get_db)) -> Message:
    check_origin(request)
    if not body.accept_terms:
        raise BadRequest("You must accept the terms and privacy notice.", code="TERMS_NOT_ACCEPTED")
    await service.register(db, email=body.email, password=body.password, full_name=body.full_name, phone=body.phone,
                     region=body.region, state_of_origin=body.state_of_origin, ip=client_ip(request))
    return Message(message="If the address can be registered, a verification email has been sent.")


@router.post("/auth/verify-email", response_model=Message, dependencies=[Depends(rate_limit("verify", 100, 3600))])
async def verify_email(body: TokenIn, db: AsyncSession = Depends(get_db)) -> Message:
    await service.verify_email(db, body.token)
    return Message(message="Email verified.")


@router.post("/auth/verify-email/resend", status_code=202, response_model=Message,
             dependencies=[Depends(rate_limit("verify_resend", 60, 3600))])
async def resend_verification(body: EmailIn, db: AsyncSession = Depends(get_db)) -> Message:
    await hit("verify_resend_email", body.email.lower(), 3, 3600)
    await service.resend_verification(db, body.email)
    return Message(message="If the account exists and is unverified, a new email has been sent.")


@router.post("/auth/login", response_model=LoginOut)
async def login(body: LoginIn, request: Request, response: Response, db: AsyncSession = Depends(get_db)) -> LoginOut:
    check_origin(request)
    ip = client_ip(request)
    await hit("login_ip", ip, 150, 300)
    await hit("login_account", f"{ip}:{body.email.lower()}", 10, 300)
    issued = await service.login(db, email=body.email, password=body.password, ip=ip, user_agent=_ua(request))
    user = await service.get_user(db, issued.session.user_id)
    if body.client == "browser":
        _set_session_cookie(response, issued)
    return LoginOut(
        user=await service.user_out(db, user),
        csrf_token=csrf_token_for(str(issued.session.id)),
        mfa_required=issued.session.mfa_required,
        mfa_enrollment_required=(issued.session.privileged and not issued.session.mfa_required
                                 and issued.session.mfa_verified_at is None),  # false for the exempt super admin
        access_token=issued.token if body.client == "api" else None,
        expires_at=issued.session.expires_at,
    )


@router.post("/auth/logout", status_code=204)
async def logout(response: Response, principal: Principal = Depends(get_principal_allow_mfa_pending),
           db: AsyncSession = Depends(get_db)) -> Response:
    await service.logout(db, principal.session)
    resp = Response(status_code=204)
    _clear_cookie(resp)
    return resp


@router.get("/auth/csrf", response_model=CsrfOut)
async def csrf(principal: Principal = Depends(get_principal_allow_mfa_pending)) -> CsrfOut:
    return CsrfOut(csrf_token=csrf_token_for(str(principal.session.id)))


@router.post("/auth/password/reset-request", status_code=202, response_model=Message,
             dependencies=[Depends(rate_limit("reset_request", 60, 3600))])
async def reset_request(body: EmailIn, request: Request, db: AsyncSession = Depends(get_db)) -> Message:
    await hit("reset_request_email", body.email.lower(), 3, 3600)
    await service.request_password_reset(db, body.email, client_ip(request))
    return Message(message="If the account exists, password reset instructions have been sent.")


@router.post("/auth/password/reset", response_model=Message, dependencies=[Depends(rate_limit("reset", 60, 3600))])
async def reset_password(body: PasswordResetIn, request: Request, db: AsyncSession = Depends(get_db)) -> Message:
    await service.reset_password(db, body.token, body.new_password, client_ip(request))
    return Message(message="Password updated. Please sign in again.")


@router.post("/auth/password/change", response_model=Message)
async def change_password(body: PasswordChangeIn, principal: Principal = Depends(require_principal),
                    db: AsyncSession = Depends(get_db)) -> Message:
    await hit("password_change", str(principal.user.id), 5, 3600)
    await service.change_password(db, principal.user, principal.session, body.current_password, body.new_password)
    return Message(message="Password changed. Other sessions were signed out.")


# ---------------------------------------------------------------- MFA
@router.post("/auth/mfa/enroll", response_model=MfaEnrollOut)
async def mfa_enroll(principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)) -> MfaEnrollOut:
    secret, uri = await service.mfa_enroll(db, principal.user)
    return MfaEnrollOut(secret=secret, otpauth_uri=uri)


@router.post("/auth/mfa/confirm", response_model=MfaConfirmOut)
async def mfa_confirm(body: MfaCodeIn, request: Request, response: Response,
                principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)) -> MfaConfirmOut:
    if not body.code:
        raise BadRequest("A 6-digit code is required.", code="MFA_CODE_REQUIRED")
    await hit("mfa", str(principal.user.id), 10, 300)
    codes, issued = await service.mfa_confirm(db, principal.user, principal.session, body.code, client_ip(request), _ua(request))
    if principal.via == "cookie":
        _set_session_cookie(response, issued)
    return MfaConfirmOut(recovery_codes=codes, csrf_token=csrf_token_for(str(issued.session.id)),
                         access_token=issued.token if principal.via == "bearer" else None)


@router.post("/auth/mfa/verify", response_model=LoginOut)
async def mfa_verify(body: MfaCodeIn, request: Request, response: Response,
               principal: Principal = Depends(get_principal_allow_mfa_pending), db: AsyncSession = Depends(get_db)) -> LoginOut:
    await hit("mfa", str(principal.user.id), 10, 300)
    issued = await service.mfa_verify_login(db, principal.user, principal.session, body.code, body.recovery_code,
                                      client_ip(request), _ua(request))
    if principal.via == "cookie":
        _set_session_cookie(response, issued)
    return LoginOut(user=await service.user_out(db, principal.user), csrf_token=csrf_token_for(str(issued.session.id)),
                    mfa_required=False, access_token=issued.token if principal.via == "bearer" else None,
                    expires_at=issued.session.expires_at)


@router.post("/auth/mfa/step-up", response_model=Message)
async def mfa_step_up(body: MfaCodeIn, request: Request, principal: Principal = Depends(require_principal),
                db: AsyncSession = Depends(get_db)) -> Message:
    await hit("mfa", str(principal.user.id), 10, 300)
    await service.step_up(db, principal.user, principal.session, body.code, body.recovery_code, client_ip(request))
    return Message(message="Step-up authentication successful.")


# ---------------------------------------------------------------- profile & sessions
@router.get("/me", response_model=UserOut)
async def me(principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)) -> UserOut:
    return await service.user_out(db, principal.user)


@router.patch("/me", response_model=UserOut)
async def update_me(body: ProfileUpdateIn, principal: Principal = Depends(require_principal),
              db: AsyncSession = Depends(get_db)) -> UserOut:
    user = await service.update_profile(db, principal.user, body.model_dump(exclude_unset=True))
    return await service.user_out(db, user)


@router.get("/me/sessions", response_model=list[SessionOut])
async def my_sessions(principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)) -> list[SessionOut]:
    return await service.list_live_sessions(db, principal.user.id, principal.session.id)


@router.delete("/me/sessions/{session_id}", status_code=204)
async def revoke_my_session(session_id: uuid.UUID, principal: Principal = Depends(require_principal),
                      db: AsyncSession = Depends(get_db)) -> Response:
    await service.revoke_own_session(db, principal.user.id, session_id)
    return Response(status_code=204)


@router.post("/me/sessions/revoke-others", response_model=Message)
async def revoke_other_sessions(principal: Principal = Depends(require_principal), db: AsyncSession = Depends(get_db)) -> Message:
    n = await service.revoke_other_sessions(db, principal.user.id, principal.session.id)
    return Message(message=f"Revoked {n} other session(s).")
