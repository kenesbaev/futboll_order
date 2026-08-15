from functools import lru_cache

from pydantic import AliasChoices, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_secret: str = "development-only-secret"
    public_web_url: str = "http://127.0.0.1:3000"
    api_public_url: str = "http://127.0.0.1:8000"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    database_url: str = Field(
        default="postgresql+psycopg://stadiongo:stadiongo@127.0.0.1:55432/stadiongo",
        validation_alias=AliasChoices("DATABASE_URL", "database_url"),
    )
    redis_url: str = "redis://127.0.0.1:56379/0"
    s3_endpoint_url: str = "http://127.0.0.1:59000"
    s3_bucket: str = "stadiongo"
    s3_access_key: str = "minio"
    s3_secret_key: str = "minio123"

    google_client_id: str = ""
    telegram_bot_token: str = ""
    telegram_bot_username: str = "StadionGoBot"
    telegram_webhook_secret: str = ""

    payme_enabled: bool = False
    payme_merchant_id: str = ""
    payme_login: str = "Paycom"
    payme_key: str = ""
    click_enabled: bool = False
    click_service_id: str = ""
    click_merchant_id: str = ""
    click_secret_key: str = ""
    sentry_dsn: str = ""

    hold_minutes: int = 10
    jwt_minutes: int = 60 * 24 * 7
    max_upload_bytes: int = 8 * 1024 * 1024

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if not self.is_production:
            return self
        missing: list[str] = []
        if len(self.app_secret) < 32 or self.app_secret == "development-only-secret":
            missing.append("APP_SECRET")
        for field_name, value in {
            "GOOGLE_CLIENT_ID": self.google_client_id,
            "TELEGRAM_BOT_TOKEN": self.telegram_bot_token,
            "TELEGRAM_WEBHOOK_SECRET": self.telegram_webhook_secret,
            "S3_ENDPOINT_URL": self.s3_endpoint_url,
            "S3_BUCKET": self.s3_bucket,
        }.items():
            if not value:
                missing.append(field_name)
        if self.s3_access_key in {"", "minio"}:
            missing.append("S3_ACCESS_KEY")
        if self.s3_secret_key in {"", "minio123"}:
            missing.append("S3_SECRET_KEY")
        if self.payme_enabled and not all((self.payme_merchant_id, self.payme_key)):
            missing.append("PAYME_MERCHANT_ID/PAYME_KEY")
        if self.click_enabled and not all(
            (self.click_service_id, self.click_merchant_id, self.click_secret_key)
        ):
            missing.append("CLICK_SERVICE_ID/CLICK_MERCHANT_ID/CLICK_SECRET_KEY")
        if missing:
            raise ValueError(f"Missing production configuration: {', '.join(missing)}")
        return self

    @property
    def allowed_origins(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
