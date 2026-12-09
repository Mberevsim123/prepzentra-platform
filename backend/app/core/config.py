"""Validated application settings (plan §4.6). Secrets are injected at runtime via environment."""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_INSECURE_DEFAULT = "change-me-insecure-development-only"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_NAME: str = "PrepZendra"
    APP_ENV: Literal["development", "test", "staging", "production"] = "development"
    APP_SECRET_KEY: str = _INSECURE_DEFAULT
    SESSION_SECRET: str = _INSECURE_DEFAULT
    # Field-level encryption keyring: "kid:base64(32+ random bytes)[,kid:...]". First key encrypts; all decrypt.
    # Must be set (and differ from APP_SECRET_KEY) in staging/production — see docs/security/encryption.md.
    FIELD_ENCRYPTION_KEYS: str = ""
    API_PREFIX: str = "/api/v1"
    PUBLIC_BASE_URL: str = "http://localhost:8000"
    FRONTEND_BASE_URL: str = "http://localhost:3000"
    ALLOWED_ORIGINS: Annotated[list[str], NoDecode] = Field(default_factory=lambda: ["http://localhost:3000"])
    EXPOSE_DOCS: bool = True
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = True

    # Data tier
    DATABASE_URL: str = "postgresql+psycopg://prepzendra:prepzendra@localhost:5432/prepzendra"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 10
    DB_STATEMENT_TIMEOUT_MS: int = 15000
    # NullPool: open a fresh connection per session. Used where each job runs in its own event loop
    # (Celery tasks, the test client), because pooled asyncio connections must not cross event loops.
    DB_NULL_POOL: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"

    # Sessions
    SESSION_COOKIE_NAME: str = "pz_session"
    SESSION_IDLE_MINUTES: int = 60 * 24
    SESSION_ABSOLUTE_HOURS: int = 24 * 14
    PRIVILEGED_SESSION_IDLE_MINUTES: int = 30
    PRIVILEGED_SESSION_ABSOLUTE_HOURS: int = 12
    STEP_UP_WINDOW_MINUTES: int = 10
    COOKIE_SECURE: bool = True
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    COOKIE_DOMAIN: str | None = None

    # Tokens
    VERIFICATION_TOKEN_HOURS: int = 48
    RESET_TOKEN_MINUTES: int = 30
    PASSWORD_MIN_LENGTH: int = 10
    PASSWORD_MAX_LENGTH: int = 128

    # Argon2id parameters (OWASP 2024 guidance: m=19 MiB, t=2, p=1 minimum)
    ARGON2_TIME_COST: int = 3
    ARGON2_MEMORY_COST_KIB: int = 65536
    ARGON2_PARALLELISM: int = 2

    # Limits
    MAX_REQUEST_BYTES: int = 1_048_576
    MAX_UPLOAD_BYTES: int = 50 * 1_048_576
    MAX_IMAGE_BYTES: int = 2 * 1_048_576
    MAX_WEBHOOK_BYTES: int = 262_144
    RATE_LIMIT_ENABLED: bool = True

    # Payments
    PAYMENT_PROVIDER: Literal["paystack", "fake"] = "fake"
    PAYSTACK_SECRET_KEY: str = ""  # from the secrets manager; never a literal in code
    PAYSTACK_BASE_URL: str = "https://api.paystack.co"
    PAYSTACK_TIMEOUT_SECONDS: float = 15.0
    PAYMENT_CALLBACK_URL: str = "http://localhost:3000/checkout/complete"
    CURRENCY: str = "NGN"
    ORDER_PAYMENT_WINDOW_MINUTES: int = 60
    PAYMENT_PENDING_RECONCILE_MINUTES: int = 15
    IDEMPOTENCY_RETENTION_DAYS: int = 7
    REFUND_AUTO_APPROVAL_LIMIT_KOBO: int = 0

    # Receipts / seller
    SELLER_NAME: str = "PrepZendra"
    SELLER_ADDRESS: str = "Nigeria"
    SELLER_EMAIL: str = "support@prepzendra.ng"
    SELLER_TAX_ID: str | None = None
    RECEIPT_PREFIX: str = "PZ-RCT"
    TAX_NOTE: str = "This is a payment receipt, not a tax invoice."

    # Fulfilment
    DEFAULT_DOWNLOAD_LIMIT: int = 5
    DOWNLOAD_GRANT_SECONDS: int = 300

    PDF_ISOLATION: Literal["process", "inline"] = "process"

    # Storage
    STORAGE_BACKEND: Literal["s3", "local"] = "local"
    STORAGE_LOCAL_PATH: str = "./var/storage"
    STORAGE_ENDPOINT: str | None = None
    STORAGE_BUCKET: str = "prepzendra-private"
    STORAGE_ACCESS_KEY: str | None = None
    STORAGE_SECRET_KEY: str | None = None
    STORAGE_REGION: str = "us-east-1"

    # Scanning
    CLAMAV_HOST: str | None = None
    CLAMAV_PORT: int = 3310

    # Email
    EMAIL_PROVIDER: Literal["http", "console", "memory"] = "console"
    EMAIL_API_URL: str | None = None
    EMAIL_API_KEY: str | None = None
    EMAIL_FROM: str = "PrepZendra <no-reply@prepzendra.ng>"
    EMAIL_WEBHOOK_SECRET: str = _INSECURE_DEFAULT
    FINANCE_ALERT_EMAIL: str = "finance@prepzendra.ng"

    # Workers / outbox
    OUTBOX_BATCH_SIZE: int = 50
    OUTBOX_MAX_ATTEMPTS: int = 8
    CELERY_BROKER_URL: str | None = None

    # Observability
    MONITORING_DSN: str | None = None
    OTEL_ENABLED: bool = False
    OTEL_SERVICE_NAME: str = "prepzendra-api"

    # AI (off by default — plan §19.2)
    AI_ENABLED: bool = False
    AI_PROVIDER: Literal["null", "http"] = "null"
    AI_API_URL: str | None = None
    AI_API_KEY: str | None = None
    AI_TIMEOUT_SECONDS: float = 20.0
    AI_DAILY_REQUEST_QUOTA: int = 500

    @field_validator("ALLOWED_ORIGINS", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip().startswith("["):
            return [o.strip().rstrip("/") for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.APP_ENV in ("staging", "production"):
            weak = [
                name
                for name in ("APP_SECRET_KEY", "SESSION_SECRET", "EMAIL_WEBHOOK_SECRET")
                if getattr(self, name) == _INSECURE_DEFAULT or len(getattr(self, name)) < 32
            ]
            if weak:
                raise ValueError(f"Insecure secret configuration for: {', '.join(weak)}")
            if not self.COOKIE_SECURE:
                raise ValueError("COOKIE_SECURE must be true outside development")
            if not self.FIELD_ENCRYPTION_KEYS.strip():
                raise ValueError("FIELD_ENCRYPTION_KEYS is required outside development")
            if self.RATE_LIMIT_ENABLED is False:
                raise ValueError("RATE_LIMIT_ENABLED must be true outside development")
        if self.APP_ENV == "production":
            if self.PAYMENT_PROVIDER != "paystack" or not self.PAYSTACK_SECRET_KEY.startswith("sk_live_"):
                raise ValueError("Production requires the Paystack provider with a live secret key")
            if self.STORAGE_BACKEND != "s3":
                raise ValueError("Production requires private S3-compatible storage")
            if not self.CLAMAV_HOST:
                raise ValueError("Production requires CLAMAV_HOST for malware scanning")
            if self.EMAIL_PROVIDER != "http":
                raise ValueError("Production requires a transactional email provider")
        if self.IDEMPOTENCY_RETENTION_DAYS < 7:
            raise ValueError("IDEMPOTENCY_RETENTION_DAYS must be at least 7")
        return self

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
