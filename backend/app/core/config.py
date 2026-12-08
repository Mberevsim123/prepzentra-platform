from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = (
        "postgresql+psycopg://prepzentra:local_dev_password@localhost:5432/prepzentra"
    )
    redis_url: str = "redis://localhost:6379/0"
    allowed_origin: str = "http://localhost:3000"
    secure_cookies: bool = True
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_starttls: bool = True
    mail_from: str = "no-reply@localhost"
    # Required for MFA; generate a Fernet key and keep it in a secret manager.
    mfa_encryption_key: str = ""
