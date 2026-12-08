import uuid

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session as DBSession

from app.core.config import Settings
from app.core.database import get_db
from app.modules.identity import schemas, service

router = APIRouter(prefix="/api/v1", tags=["identity"])


def context(request: Request) -> service.RequestContext:
    return service.RequestContext(
        request_id=request.state.request_id,
        session_token=request.cookies.get("pz_session", ""),
        csrf_token=request.headers.get("X-CSRF-Token", ""),
        unsafe=request.method not in ("GET", "HEAD", "OPTIONS"),
    )


def set_session_cookies(response: Response, credentials: tuple[str, str]) -> None:
    token, csrf = credentials
    options = dict(secure=Settings().secure_cookies, samesite="lax", path="/")
    response.set_cookie("pz_session", token, httponly=True, max_age=43200, **options)
    response.set_cookie("pz_csrf", csrf, httponly=False, max_age=43200, **options)


@router.post("/auth/register", status_code=202)
def register(body: schemas.Register, request: Request, db: DBSession = Depends(get_db)):
    return service.register(body, context(request), db)


@router.post("/auth/verification-request", status_code=202)
def verification_request(body: schemas.EmailRequest, db: DBSession = Depends(get_db)):
    return service.verification_request(body, db)


@router.post("/auth/verify-email")
def verify_email(body: schemas.TokenRequest, request: Request, db: DBSession = Depends(get_db)):
    return service.verify_email(body, context(request), db)


@router.post("/auth/login")
def login(
    body: schemas.Login, request: Request, response: Response, db: DBSession = Depends(get_db)
):
    result, credentials = service.login(body, context(request), db)
    set_session_cookies(response, credentials)
    return result


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: DBSession = Depends(get_db)):
    result = service.logout(context(request), db)
    response.delete_cookie("pz_session", path="/")
    response.delete_cookie("pz_csrf", path="/")
    return result


@router.post("/auth/password/reset-request", status_code=202)
def request_reset(body: schemas.EmailRequest, db: DBSession = Depends(get_db)):
    return service.request_reset(body, db)


@router.post("/auth/password/reset")
def reset(body: schemas.ResetRequest, request: Request, db: DBSession = Depends(get_db)):
    return service.reset(body, context(request), db)


@router.get("/me")
def me(request: Request, db: DBSession = Depends(get_db)):
    return service.me(context(request), db)


@router.patch("/me")
def update_me(body: schemas.ProfileUpdate, request: Request, db: DBSession = Depends(get_db)):
    return service.update_me(body, context(request), db)


@router.post("/auth/mfa/enroll")
def enroll_mfa(request: Request, db: DBSession = Depends(get_db)):
    return service.enroll_mfa(context(request), db)


@router.post("/auth/mfa/confirm")
def confirm_mfa(
    body: schemas.OTPRequest, request: Request, response: Response, db: DBSession = Depends(get_db)
):
    result, credentials = service.confirm_mfa(body, context(request), db)
    set_session_cookies(response, credentials)
    return result


@router.post("/admin/users/{user_id}/roles")
def assign_role(
    user_id: uuid.UUID, body: schemas.RoleChange, request: Request, db: DBSession = Depends(get_db)
):
    return service.assign_role(user_id, body, context(request), db)


@router.delete("/admin/users/{user_id}/roles/{role_name}")
def remove_role(
    user_id: uuid.UUID, role_name: str, request: Request, db: DBSession = Depends(get_db)
):
    return service.remove_role(user_id, role_name, context(request), db)
