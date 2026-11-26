import math
from functools import lru_cache
from typing import Literal

from pydantic import (
    AliasChoices,
    AnyHttpUrl,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "FUNDISAFI"
    app_env: str = "development"
    debug: bool = False
    database_url: str = (
        "postgresql+asyncpg://postgres:postgres@localhost:5432/fundisafi"
    )
    at_environment: Literal["sandbox", "production"] = "sandbox"
    at_username: str | None = None
    at_api_key: SecretStr | None = None
    at_ussd_callback_token: SecretStr | None = None
    jwt_secret_key: SecretStr = Field(
        default=SecretStr("development-only-secret-change-before-deploying"),
        validation_alias=AliasChoices("SECRET_KEY", "JWT_SECRET_KEY"),
    )
    admin_api_key: SecretStr | None = None
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    registration_token_expire_minutes: int = 10
    otp_expire_minutes: int = 5
    otp_resend_cooldown_seconds: int = 60
    otp_max_attempts: int = 5
    mpesa_env: Literal["mock", "sandbox", "production"] = "mock"
    mpesa_consumer_key: SecretStr | None = None
    mpesa_consumer_secret: SecretStr | None = None
    mpesa_shortcode: str | None = None
    mpesa_passkey: SecretStr | None = None
    mpesa_callback_url: AnyHttpUrl | None = None
    mpesa_callback_token: SecretStr | None = None
    mpesa_transaction_type: Literal[
        "CustomerPayBillOnline",
        "CustomerBuyGoodsOnline",
    ] = "CustomerPayBillOnline"
    mpesa_timeout_seconds: float = 15.0

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_postgres_url(cls, value: object) -> object:
        if isinstance(value, str):
            for prefix in ("postgres://", "postgresql://"):
                if value.startswith(prefix):
                    return f"postgresql+asyncpg://{value[len(prefix):]}"
        return value

    @property
    def secret_key(self) -> SecretStr:
        """Expose the JWT signing secret for existing SECRET_KEY consumers."""

        return self.jwt_secret_key

    @model_validator(mode="after")
    def validate_auth_settings(self) -> "Settings":
        if self.jwt_algorithm not in {"HS256", "HS384", "HS512"}:
            raise ValueError("JWT_ALGORITHM must be a supported HMAC algorithm.")
        if self.app_env.lower() != "development":
            if self.debug:
                raise ValueError("DEBUG must be false outside development.")
            if len(self.jwt_secret_key.get_secret_value()) < 32:
                raise ValueError(
                    "SECRET_KEY must contain at least 32 characters "
                    "outside development."
                )
            if self.jwt_secret_key.get_secret_value().startswith(
                "development-only-"
            ):
                raise ValueError(
                    "Set SECRET_KEY to a unique secret outside development."
                )
            if self.admin_api_key is not None:
                admin_key = self.admin_api_key.get_secret_value()
                if admin_key.strip() and len(admin_key) < 32:
                    raise ValueError(
                        "ADMIN_API_KEY must contain at least 32 characters "
                        "outside development."
                    )
            if (
                self.at_ussd_callback_token is None
                or len(self.at_ussd_callback_token.get_secret_value()) < 32
            ):
                raise ValueError(
                    "AT_USSD_CALLBACK_TOKEN must contain at least 32 "
                    "characters outside development."
                )
        if self.access_token_expire_minutes <= 0:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES must be positive.")
        if self.registration_token_expire_minutes <= 0:
            raise ValueError(
                "REGISTRATION_TOKEN_EXPIRE_MINUTES must be positive."
            )
        if self.otp_expire_minutes <= 0:
            raise ValueError("OTP_EXPIRE_MINUTES must be positive.")
        if self.otp_resend_cooldown_seconds < 0:
            raise ValueError("OTP_RESEND_COOLDOWN_SECONDS cannot be negative.")
        if self.otp_max_attempts <= 0:
            raise ValueError("OTP_MAX_ATTEMPTS must be positive.")
        if (
            not math.isfinite(self.mpesa_timeout_seconds)
            or self.mpesa_timeout_seconds <= 0
        ):
            raise ValueError("MPESA_TIMEOUT_SECONDS must be positive.")
        if self.mpesa_env == "mock" and self.app_env.lower() != "development":
            raise ValueError("MPESA_ENV=mock is allowed only in development.")
        if self.mpesa_env != "mock":
            required_secrets = (
                self.mpesa_consumer_key,
                self.mpesa_consumer_secret,
                self.mpesa_passkey,
            )
            if (
                any(
                    secret is None or not secret.get_secret_value().strip()
                    for secret in required_secrets
                )
                or not self.mpesa_shortcode
                or not self.mpesa_shortcode.isdigit()
                or self.mpesa_callback_url is None
                or self.mpesa_callback_token is None
                or len(self.mpesa_callback_token.get_secret_value()) < 32
            ):
                raise ValueError(
                    "Daraja mode requires consumer credentials, numeric "
                    "shortcode, callback URL, and a callback token of at "
                    "least 32 characters."
                )
            if (
                self.mpesa_env == "production"
                and self.mpesa_callback_url.scheme != "https"
            ):
                raise ValueError(
                    "MPESA_CALLBACK_URL must use HTTPS in production."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return a cached settings instance."""

    return Settings()

