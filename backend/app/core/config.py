"""Validated application settings (plan §4.6). Secrets are injected at runtime via environment."""

from __future__ import annotations

import os
from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_INSECURE_DEFAULT = "change-me-insecure-development-only"


class Settings(BaseSettings):
    # The test suite never reads the developer's .env (real keys, live AI providers): APP_ENV=test → no env file.
    model_config = SettingsConfigDict(env_file=None if os.environ.get("APP_ENV") == "test" else ".env",
                                      env_file_encoding="utf-8", extra="ignore")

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
    DB_POOL_TIMEOUT_SECONDS: int = 8  # when overloaded, say "try again" soon instead of hanging
    DB_STATEMENT_TIMEOUT_MS: int = 15000
    # Encryption on the way to PostgreSQL. Empty: "require" in staging and production, the driver's default elsewhere.
    # "verify-full" also checks the server's identity, for hosts with a certificate from a public authority.
    DB_SSLMODE: str = ""
    # NullPool: open a fresh connection per session. Used where each job runs in its own event loop
    # (Celery tasks, the test client), because pooled asyncio connections must not cross event loops.
    DB_NULL_POOL: bool = False
    REDIS_URL: str = "redis://localhost:6379/0"

    # Sessions
    SESSION_COOKIE_NAME: str = "pz_session"
    SESSION_IDLE_MINUTES: int = 60 * 24 * 31
    SESSION_ABSOLUTE_HOURS: int = 24 * 31
    PRIVILEGED_SESSION_IDLE_MINUTES: int = 30
    PRIVILEGED_SESSION_ABSOLUTE_HOURS: int = 12
    STEP_UP_WINDOW_MINUTES: int = 10
    # The single super administrator may sign in without two-factor authentication (owner's decision, 2026-12-09).
    # Applies only to the super_admin role and only while that account has no confirmed MFA factor; every super
    # admin sign-in triggers a security alert instead. Set false to require MFA for the super admin as well.
    SUPER_ADMIN_MFA_EXEMPT: bool = True
    # The super admin publishes in one step: their own sign-off stands in for the rights record and the second
    # approver (maker-checker still applies to every other role). Every such publish is audited.
    SUPER_ADMIN_DIRECT_PUBLISH: bool = True
    COOKIE_SECURE: bool = True
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    COOKIE_DOMAIN: str | None = None
    # Header set by the hosting platform's edge proxy that holds the real client IP and that clients cannot forge,
    # e.g. "X-Real-IP" on Railway, "CF-Connecting-IP" behind Cloudflare. Empty: use the socket peer (uvicorn applies
    # X-Forwarded-For from trusted proxies). Used for rate limiting and audit records.
    CLIENT_IP_HEADER: str = ""

    # Google Sign-In web client (separate from the Gmail sending credentials).
    GOOGLE_SIGNIN_CLIENT_ID: str = ""
    GOOGLE_SIGNIN_CLIENT_SECRET: str = ""
    GOOGLE_SIGNIN_REDIRECT_URI: str = ""

    # Tokens
    VERIFICATION_TOKEN_HOURS: int = 48
    RESET_TOKEN_MINUTES: int = 60
    STAFF_INVITE_HOURS: int = 72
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
    # Flood guard: requests a minute from one address, per API process, before any database work. Generous because
    # Nigerian mobile networks put many people behind one address; the per-account limits are the strict ones.
    ADDRESS_REQUESTS_PER_MINUTE: int = 3000
    # A request body must arrive completely within this time (slow-upload attacks hold connections open).
    REQUEST_BODY_SECONDS: float = 30.0
    UPLOAD_BODY_SECONDS: float = 300.0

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
    # "virtual" (bucket in the host name: Railway Buckets, Cloudflare R2, AWS), "path" (MinIO) or "auto".
    STORAGE_ADDRESSING_STYLE: Literal["auto", "virtual", "path"] = "auto"

    # Scanning
    CLAMAV_HOST: str | None = None
    CLAMAV_PORT: int = 3310

    # Email
    EMAIL_PROVIDER: Literal["smtp", "http", "gmail", "console", "memory"] = "console"
    # SMTP (Gmail: smtp.gmail.com, 587, STARTTLS; the password is a Google App Password, not the account password)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_IMPLICIT_TLS: bool = False  # true for port 465
    SMTP_USERNAME: str | None = None
    SMTP_PASSWORD: str | None = None
    EMAIL_API_URL: str | None = None
    EMAIL_API_KEY: str | None = None
    # Request format of the HTTP email API: "resend" (Resend and compatible APIs, Bearer token) or "brevo"
    # (Brevo transactional email, api-key header; a single verified sender address is enough, no domain needed).
    # Use an HTTP API where the host blocks outbound SMTP (e.g. Railway below the Pro plan).
    EMAIL_API_FORMAT: Literal["resend", "brevo"] = "resend"
    # Gmail API (EMAIL_PROVIDER=gmail): sends as your Google account over HTTPS, for hosts that block SMTP.
    # An OAuth client (Google Cloud, "Desktop app") plus a refresh token for the gmail.send scope; get the token with
    # scripts/gmail_authorize.py. EMAIL_FROM must use that Google account's address.
    GMAIL_CLIENT_ID: str | None = None
    GMAIL_CLIENT_SECRET: str | None = None
    GMAIL_REFRESH_TOKEN: str | None = None
    EMAIL_FROM: str = "PrepZendra <no-reply@prepzendra.ng>"
    EMAIL_WEBHOOK_SECRET: str = _INSECURE_DEFAULT
    FINANCE_ALERT_EMAIL: str = "finance@prepzendra.ng"

    # SMS (transactional and security texts; never links carrying tokens)
    SMS_PROVIDER: Literal["termii", "console", "memory", "none"] = "console"
    SMS_DEFAULT_COUNTRY_CODE: str = "234"
    TERMII_API_KEY: str | None = None
    TERMII_BASE_URL: str = "https://v3.api.termii.com"  # use the base URL shown on your Termii dashboard
    TERMII_SENDER_ID: str = "PrepZendra"  # must be approved by Termii; max 11 characters
    TERMII_CHANNEL: Literal["dnd", "generic"] = "dnd"  # dnd reaches numbers on Nigeria's Do-Not-Disturb list

    # Workers / outbox
    OUTBOX_BATCH_SIZE: int = 50
    OUTBOX_MAX_ATTEMPTS: int = 8
    # Uploads are scanned and sanitised straight away inside the upload request, within this many seconds; a file
    # that needs longer is finished by the worker. 0 = always leave it to the worker.
    FILE_SCAN_INLINE_SECONDS: float = 5
    CELERY_BROKER_URL: str | None = None

    # Observability
    MONITORING_DSN: str | None = None
    OTEL_ENABLED: bool = False
    OTEL_SERVICE_NAME: str = "prepzendra-api"

    # AI (off by default — plan §19.2)
    AI_ENABLED: bool = False
    # "gateway" routes the classic single-shot features (e.g. Suggest tags) through the multi-provider gateway.
    AI_PROVIDER: Literal["null", "http", "gateway"] = "null"
    AI_API_URL: str | None = None
    AI_API_KEY: str | None = None
    AI_TIMEOUT_SECONDS: float = 20.0
    AI_DAILY_REQUEST_QUOTA: int = 500

    # Multi-provider AI gateway (docs/agents.md §2.1). Providers without a key are skipped; order = fallback order.
    AI_PROVIDER_ORDER: str = "anthropic,openai,gemini,groq"
    AI_REQUEST_TIMEOUT_SECONDS: float = 90.0
    AI_REQUEST_RETRIES: int = 2
    AI_CIRCUIT_FAILURES: int = 3            # consecutive failures that open a provider's circuit
    AI_CIRCUIT_COOLDOWN_SECONDS: float = 60.0
    ANTHROPIC_API_KEY: str | None = None    # from the secrets manager; never a literal in code
    ANTHROPIC_MODEL: str = "claude-opus-5-5"
    ANTHROPIC_REFUSAL_FALLBACKS: bool = True  # server-side fallback model when Claude declines (beta)
    OPENAI_API_KEY: str | None = None
    OPENAI_MODEL: str = "gpt-5"
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    GEMINI_API_KEY: str | None = None
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"  # gemini-2.5-flash is closed to new users
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com"
    GROQ_API_KEY: str | None = None
    GROQ_MODEL: str = "openai/gpt-oss-120b"  # llama-3.3-70b-versatile was removed by Groq
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    # USD per million tokens [input, output], by model id. Unknown models use the (deliberately high) default so
    # cost ceilings fail safe rather than open.
    AI_PRICES_PER_MTOK: dict[str, list[float]] = {
        "claude-opus-5-5": [4.0, 20.0], "claude-sonnet-5-5": [2.0, 10.0], "claude-haiku-5-5": [0.10, 0.50],
    }
    AI_DEFAULT_PRICE_PER_MTOK: list[float] = [10.0, 40.0]

    # Agents (docs/agents.md). Off until the owner enables them; the admin kill switch also stops them at runtime.
    AGENTS_ENABLED: bool = False
    AGENT_MAX_STEPS: int = 8                  # model turns per task (loop guard)
    AGENT_MAX_TOOL_CALLS_PER_STEP: int = 4
    AGENT_MAX_DELEGATION_DEPTH: int = 2
    AGENT_MAX_OUTPUT_TOKENS: int = 4096       # per model call
    AGENT_DEFAULT_TOKEN_BUDGET: int = 60_000  # per task, all calls (incl. delegated sub-tasks)
    AGENT_DEFAULT_COST_BUDGET_USD: float = 0.50
    AGENT_DAILY_COST_LIMIT_USD: float = 5.0   # all agents, all tasks
    AGENT_TASK_DEADLINE_MINUTES: int = 30
    AGENT_MEDIUM_RISK_POLICY: Literal["approve", "auto"] = "approve"
    AGENT_CONCURRENCY: int = 3                # tasks run in parallel per worker
    # Context & memory (docs/agents.md §6)
    AGENT_CONTEXT_TOKEN_BUDGET: int = 3000         # retrieved context injected per task (estimated tokens)
    AGENT_CONVERSATION_TOKEN_LIMIT: int = 120_000  # a task whose history grows past this stops cleanly
    AGENT_SESSION_TTL_DAYS: int = 30
    AGENT_MEMORY_TTL_DAYS: int = 90
    AGENT_CONFIDENTIAL_MEMORY_TTL_DAYS: int = 30
    AGENT_WORKING_MEMORY_TTL_SECONDS: int = 86_400
    AGENT_RETENTION_DAYS: int = 90                 # finished tasks' outputs/conversations are purged after this
    # Alerts
    AGENT_ALERT_MIN_TASKS: int = 3                 # failure-rate alerts need at least this many tasks in the hour
    AGENT_ALERT_FAILURE_RATE: float = 0.5

    # Exam question generation (docs/examination-engine/phase3-ai-questions.md). It counts towards the daily limit
    # above and stops earlier, so the other agents can still work.
    QUESTION_AI_DAILY_BUDGET_USD: float = 4.0
    QUESTION_BATCH_SIZE: int = 5              # questions per job
    QUESTION_JOB_CONCURRENCY: int = 2         # jobs running at once, all workers together
    QUESTION_JOB_QUEUE_LIMIT: int = 10
    QUESTION_JOB_MAX_ATTEMPTS: int = 3
    QUESTION_AI_MAX_OUTPUT_TOKENS: int = 8000

    # Candidate practice
    PRACTICE_DAILY_QUESTIONS: int = 600            # questions given to one candidate in 24 hours (stops bulk copying)
    PRACTICE_SUBJECTS_CACHE_SECONDS: int = 60
    # Customer assistant: the only agent customers may talk to
    AGENT_CUSTOMER_AGENT: str = "support"
    # Web research (SSRF-safe fetch; docs/agents.md §9)
    WEB_USER_AGENT: str = "PrepZentraResearchBot/1.0 (+https://prepzentra.com/bot)"
    WEB_FETCH_TIMEOUT_SECONDS: float = 10.0
    WEB_FETCH_MAX_BYTES: int = 2_000_000
    WEB_FETCH_MAX_PDF_BYTES: int = 15_000_000
    WEB_FETCH_MAX_REDIRECTS: int = 3
    WEB_DOMAIN_MIN_INTERVAL_SECONDS: float = 5.0   # politeness per domain
    WEB_BLOCKED_DOMAINS: list[str] = []
    WEB_SEARCH_PROVIDER: Literal["none", "brave"] = "none"
    BRAVE_SEARCH_API_KEY: str | None = None

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _psycopg_driver(cls, v: object) -> object:
        """Managed platforms (Railway, Azure, Cloud SQL, Heroku-style) hand out postgres:// or postgresql:// URLs;
        SQLAlchemy needs the psycopg 3 driver named explicitly."""
        if isinstance(v, str):
            for prefix in ("postgres://", "postgresql://"):
                if v.startswith(prefix):
                    return "postgresql+psycopg://" + v[len(prefix):]
        return v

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
            if self.EMAIL_PROVIDER not in ("http", "smtp", "gmail"):
                raise ValueError("Production requires a transactional email provider")
            local = [n for n in ("FRONTEND_BASE_URL", "PAYMENT_CALLBACK_URL")
                     if urlsplit(getattr(self, n)).hostname in (None, "localhost", "127.0.0.1", "::1")]
            if local:  # sign-in, email links and the return from Paystack would lead nowhere
                raise ValueError(f"Production requires the website's real address in: {', '.join(local)}")
            plain = [n for n in ("FRONTEND_BASE_URL", "PUBLIC_BASE_URL", "PAYMENT_CALLBACK_URL", "PAYSTACK_BASE_URL", "STORAGE_ENDPOINT",
                                 "EMAIL_API_URL", "TERMII_BASE_URL", "AI_API_URL", "OPENAI_BASE_URL", "GEMINI_BASE_URL",
                                 "GROQ_BASE_URL")
                     if getattr(self, n) and not getattr(self, n).startswith("https://")]
            if plain:  # customer data, payments and keys travel to these addresses
                raise ValueError(f"Production requires an https:// address in: {', '.join(plain)}")
            if self.SMS_PROVIDER == "console":
                raise ValueError("Production requires SMS_PROVIDER=termii (or none)")
        if self.IDEMPOTENCY_RETENTION_DAYS < 7:
            raise ValueError("IDEMPOTENCY_RETENTION_DAYS must be at least 7")
        return self

    @property
    def database_connect_args(self) -> dict[str, str]:
        """Refuse an unencrypted database connection outside development, unless the URL itself says otherwise."""
        if "sslmode=" in self.DATABASE_URL:
            return {}
        mode = self.DB_SSLMODE or ("require" if self.APP_ENV in ("staging", "production") else "")
        return {"sslmode": mode} if mode else {}

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
