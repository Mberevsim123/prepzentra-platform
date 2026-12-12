from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field

from app.core.geo import Region, State
from app.core.schemas import ResponseModel, StrictModel

PHONE_PATTERN = r"^\+?[0-9 ]{7,20}$"


class RegisterIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=32, pattern=PHONE_PATTERN)
    region: Region | None = Field(default=None, description="Geopolitical zone of residence")
    state_of_origin: State | None = None
    accept_terms: bool = Field(description="Consent to terms and privacy notice (NDPA)")


class LoginIn(StrictModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    client: Literal["browser", "api"] = "browser"


class TokenIn(StrictModel):
    token: str = Field(min_length=10, max_length=200)


class EmailIn(StrictModel):
    email: EmailStr


class PasswordResetIn(StrictModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=1, max_length=256)


class PasswordChangeIn(StrictModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class MfaCodeIn(StrictModel):
    code: str | None = Field(default=None, pattern=r"^\d{6}$")
    recovery_code: str | None = Field(default=None, min_length=8, max_length=32)


class ProfileUpdateIn(StrictModel):
    full_name: str | None = Field(default=None, max_length=200)
    phone: str | None = Field(default=None, max_length=32, pattern=PHONE_PATTERN)
    region: Region | None = None
    state_of_origin: State | None = None


class UserOut(ResponseModel):
    id: uuid.UUID
    email: str
    full_name: str | None
    phone: str | None
    region: str | None = None
    state_of_origin: str | None = None
    status: str
    verified_at: datetime | None
    created_at: datetime
    roles: list[str] = []
    mfa_enabled: bool = False


class LoginOut(ResponseModel):
    user: UserOut
    csrf_token: str
    mfa_required: bool
    mfa_enrollment_required: bool = False
    access_token: str | None = None
    expires_at: datetime


class MfaEnrollOut(ResponseModel):
    secret: str
    otpauth_uri: str


class MfaConfirmOut(ResponseModel):
    recovery_codes: list[str]
    csrf_token: str
    access_token: str | None = None


class SessionOut(ResponseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip_address: str | None
    user_agent: str | None
    current: bool = False


class CsrfOut(ResponseModel):
    csrf_token: str


# ---------------------------------------------------------------------------------------- administration
class RoleChangeIn(StrictModel):
    role: Literal["customer", "editor", "publisher", "finance_officer", "support_officer", "administrator", "audit_reader",
                  "super_admin"]
    action: Literal["assign", "remove"] = "assign"


StaffRoleName = Literal["editor", "publisher", "finance_officer", "support_officer", "administrator", "audit_reader"]


class StaffCreateIn(StrictModel):
    """New staff account from the admin console. Without a temporary password the person sets their own from the
    emailed link; with one, they can sign in straight away and should change it."""
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    roles: list[StaffRoleName] = Field(min_length=1, max_length=6)
    temporary_password: str | None = Field(None, min_length=10, max_length=128)


class StaffCreateOut(ResponseModel):
    user: UserOut
    created: bool
    invite_sent: bool


class StatusChangeIn(StrictModel):
    status: Literal["ACTIVE", "SUSPENDED"]
    reason: str = Field(min_length=3, max_length=500)


class RoleOut(ResponseModel):
    name: str
    description: str | None
    permissions: list[str]
