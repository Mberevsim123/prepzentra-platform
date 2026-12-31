"""Google OpenID Connect authorization-code flow for browser sessions."""
from __future__ import annotations

import base64
import hashlib
import json
import secrets
from urllib.parse import urlencode

import httpx
import jwt
from email_validator import EmailNotValidError, validate_email
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import Conflict, Forbidden
from app.core.rate_limit import client_ip, hit
from app.core.redis import get_redis
from app.core.security import (
    DecryptionError,
    constant_time_equals,
    decrypt_field,
    encrypt_field,
    generate_token,
    hash_token,
)
from app.modules.identity import service

router = APIRouter(tags=["identity"])
COOKIE = "pz_google_state"
TTL = 600
AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"


def _safe_next(value: str | None) -> str:
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/account"
    if any(ord(character) < 32 or ord(character) == 127 for character in value):
        return "/account"
    return value[:1000]


def _login_redirect(error: str) -> RedirectResponse:
    response = RedirectResponse(f"{settings.FRONTEND_BASE_URL.rstrip('/')}/login?{urlencode({'google_error': error})}", status_code=303)
    response.delete_cookie(COOKIE, path="/", domain=settings.COOKIE_DOMAIN)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/auth/google/start", include_in_schema=False)
async def google_start(request: Request, next: str = "/account") -> RedirectResponse:
    await hit("google_start", client_ip(request), 30, 300)
    if not all((settings.GOOGLE_SIGNIN_CLIENT_ID, settings.GOOGLE_SIGNIN_CLIENT_SECRET,
                settings.GOOGLE_SIGNIN_REDIRECT_URI)):
        return _login_redirect("unavailable")
    state, nonce, verifier = generate_token(), generate_token(), generate_token(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    await get_redis().set(f"google_oauth:{hash_token(state)}", encrypt_field(
        json.dumps({"nonce": nonce, "verifier": verifier, "next": _safe_next(next)}), "redis.google_oauth"), ex=TTL)
    params = {"client_id": settings.GOOGLE_SIGNIN_CLIENT_ID, "redirect_uri": settings.GOOGLE_SIGNIN_REDIRECT_URI,
              "response_type": "code", "scope": "openid email profile", "state": state, "nonce": nonce,
              "code_challenge": challenge, "code_challenge_method": "S256"}
    response = RedirectResponse(f"{AUTHORIZE_URL}?{urlencode(params)}", status_code=302)
    response.set_cookie(COOKIE, state, max_age=TTL, httponly=True, secure=settings.COOKIE_SECURE,
                        samesite="lax", domain=settings.COOKIE_DOMAIN, path="/")
    response.headers["Cache-Control"] = "no-store"
    return response


async def _google_claims(code: str, verifier: str, nonce: str) -> dict:
    async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
        token_response = await client.post(TOKEN_URL, data={
            "code": code, "client_id": settings.GOOGLE_SIGNIN_CLIENT_ID,
            "client_secret": settings.GOOGLE_SIGNIN_CLIENT_SECRET, "redirect_uri": settings.GOOGLE_SIGNIN_REDIRECT_URI,
            "grant_type": "authorization_code", "code_verifier": verifier,
        })
        token_response.raise_for_status()
        token = token_response.json()["id_token"]
        header = jwt.get_unverified_header(token)
        if header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
            raise ValueError("Invalid Google token header")
        keys_response = await client.get(JWKS_URL)
        keys_response.raise_for_status()
        key = next((entry for entry in keys_response.json()["keys"] if entry.get("kid") == header["kid"]), None)
        if key is None:
            raise ValueError("Unknown Google signing key")
        claims = jwt.decode(token, jwt.PyJWK.from_dict(key).key, algorithms=["RS256"],
                            audience=settings.GOOGLE_SIGNIN_CLIENT_ID,
                            issuer=["https://accounts.google.com", "accounts.google.com"],
                            options={"require": ["exp", "iat", "iss", "aud", "sub", "nonce"]})
        if not isinstance(claims.get("nonce"), str) or not secrets.compare_digest(claims["nonce"], nonce):
            raise ValueError("Invalid Google nonce")
        if ((isinstance(claims.get("aud"), list) or claims.get("azp") is not None)
                and claims.get("azp") != settings.GOOGLE_SIGNIN_CLIENT_ID):
            raise ValueError("Invalid authorized party")
        if claims.get("email_verified") is not True or not isinstance(claims.get("email"), str):
            raise ValueError("Google email is not verified")
        try:
            claims["email"] = validate_email(claims["email"], check_deliverability=False).normalized
        except EmailNotValidError as exc:
            raise ValueError("Invalid Google email") from exc
        if not isinstance(claims.get("sub"), str) or not 1 <= len(claims["sub"]) <= 255:
            raise ValueError("Invalid Google subject")
        return claims


@router.get("/auth/google/callback", include_in_schema=False)
async def google_callback(request: Request, state: str = "", code: str = "", error: str = "",
                          db: AsyncSession = Depends(get_db)) -> RedirectResponse:
    await hit("google_callback", client_ip(request), 30, 300)
    cookie = request.cookies.get(COOKIE, "")
    if not state or not cookie or not constant_time_equals(state, cookie):
        return _login_redirect("invalid")
    saved = await get_redis().getdel(f"google_oauth:{hash_token(state)}")
    if not saved or error or not code:
        return _login_redirect("cancelled" if error else "invalid")
    try:
        data = json.loads(decrypt_field(saved.decode() if isinstance(saved, bytes) else saved, "redis.google_oauth"))
        claims = await _google_claims(code, data["verifier"], data["nonce"])
        domain = claims["email"].rsplit("@", 1)[-1].lower()
        hosted_domain = claims.get("hd")
        authoritative = domain == "gmail.com" or (isinstance(hosted_domain, str) and hosted_domain.lower() == domain)
        issued = await service.google_login(db, subject=claims["sub"], email=claims["email"],
                                            name=claims.get("name") if isinstance(claims.get("name"), str) else None,
                                            ip=client_ip(request), user_agent=request.headers.get("user-agent"),
                                            authoritative_email=authoritative)
    except Conflict:
        return _login_redirect("existing")
    except Forbidden:
        return _login_redirect("failed")
    except (httpx.HTTPError, jwt.PyJWTError, DecryptionError, ValueError, KeyError, TypeError):
        return _login_redirect("failed")
    destination = _safe_next(data.get("next"))
    if issued.session.privileged and destination == "/account":
        destination = "/admin"
    if issued.session.mfa_required:
        destination = "/login?" + urlencode({"google_mfa": "1", "next": destination})
    elif issued.session.privileged and issued.session.mfa_verified_at is None:
        destination = "/account/security?" + urlencode({"enroll": "1", "next": destination})
    response = RedirectResponse(settings.FRONTEND_BASE_URL.rstrip("/") + destination, status_code=303)
    response.delete_cookie(COOKIE, path="/", domain=settings.COOKIE_DOMAIN)
    from app.modules.identity.router import _set_session_cookie

    _set_session_cookie(response, issued)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response
