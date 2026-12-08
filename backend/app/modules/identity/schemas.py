from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Register(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    phone_number: str | None = Field(default=None, max_length=32)
    region: str | None = Field(default=None, max_length=128)
    state_of_origin: str | None = Field(default=None, max_length=128)


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(max_length=128)
    otp: str | None = Field(default=None, min_length=6, max_length=6)


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=32, max_length=256)


class ResetRequest(TokenRequest):
    password: str = Field(min_length=12, max_length=128)


class OTPRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    otp: str = Field(min_length=6, max_length=6)


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone_number: str | None = Field(default=None, max_length=32)
    region: str | None = Field(default=None, max_length=128)
    state_of_origin: str | None = Field(default=None, max_length=128)


class RoleChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(min_length=1, max_length=64)
