from datetime import timedelta, timezone
from decimal import Decimal
from os import getenv
from typing import Annotated, Any, Literal, TypeGuard, get_args
from uuid import UUID

from dotenv import load_dotenv
from pydantic import (
    UUID4,
    AliasChoices,
    AwareDatetime,
    EmailStr,
    Field,
    PostgresDsn,
    SecretStr,
    ValidationInfo,
    field_validator,
)
from pydantic_core import MultiHostUrl
from pydantic_settings import BaseSettings, SettingsConfigDict

load_dotenv("")

_ENVS = Literal["development", "testing", "staging", "production"]
_BILLING_TAX_BEHAVIOR = Literal["exclusive"]
_BILLING_TAX_MISSING_COUNTRY_MODE = Literal["block", "skip"]


def _is_valid_env(env: str | None) -> TypeGuard[_ENVS]:
    return env in get_args(_ENVS)


_ENV = getenv("DEPLOYMENT_ENV")
_DEPLOYMENT_ENV: _ENVS = _ENV if _is_valid_env(_ENV) else "development"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # `.env.local` takes priority over `.env`
        env_file=(".env", f".env.{_DEPLOYMENT_ENV}", ".env.local"),
        extra="allow",
    )

    APP_NAME: str = "virtual-lab-manager service"
    APP_VERSION: str | None = None
    COMMIT_SHA: str | None = None
    APP_DEBUG: bool = False
    DEPLOYMENT_ENV: _ENVS = _DEPLOYMENT_ENV
    BASE_PATH: str = ""
    DEBUG_DATABASE_ECHO: bool = False
    CORS_ORIGINS: list[str] = []
    CORS_ORIGIN_REGEX: str | None = None
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 15432
    POSTGRES_USER: str = "vlm"
    POSTGRES_PASSWORD: str = "vlm"
    POSTGRES_DB: str = "vlm"
    DATABASE_URI: PostgresDsn = PostgresDsn(
        url=MultiHostUrl("postgresql+asyncpg://vlm:vlm@localhost:15432/vlm")
    )

    KC_SERVER_URI: str = "http://localhost:9090/"
    KC_USER_NAME: str = "admin"
    KC_PASSWORD: str = "admin"
    KC_CLIENT_ID: str = "obpapp"
    KC_CLIENT_SECRET: str = "obp-secret"
    KC_REALM_NAME: str = "obp-realm"
    DEPLOYMENT_NAMESPACE: str = "https://openbraininstitute.org"
    LANDING_NAMESPACE: str = "https://openbraininstitute.org"
    VLAB_ADMIN_PATH: str = "/app/virtual-lab/sync"

    MAIL_USERNAME: str = "dummyusername"
    MAIL_PASSWORD: SecretStr = SecretStr("dummypassword")
    MAIL_FROM: EmailStr = "obp@bbp.org"
    MAIL_PORT: int = 1025
    MAIL_SERVER: str = "localhost"
    MAIL_STARTTLS: bool = False

    MAIL_SSL_TLS: bool = False
    USE_CREDENTIALS: bool = True
    VALIDATE_CERTS: bool = False

    INVITE_JWT_SECRET: str = "TEST_JWT_SECRET"
    INVITE_WEBHOOK_SECRET: str = ""
    INVITE_EXPIRES_IN_DAYS: int = 7
    INVITE_LINK_BASE: str = "http://localhost:3000"

    STRIPE_SECRET_KEY: str = ""
    STRIPE_DEVICE_NAME: str = ""
    STRIPE_WEBHOOK_SECRET: str = getenv("STRIPE_WEBHOOK_SECRET", "")
    STRIPE_API_VERSION: str = "2024-04-10"
    STRIPE_CREDIT_TAX_CODE: str | None = None

    BILLING_TAX_ENABLED: bool = True
    BILLING_TAX_ENABLED_COUNTRIES: str = "CH"
    BILLING_TAX_BEHAVIOR: _BILLING_TAX_BEHAVIOR = "exclusive"
    BILLING_TAX_MISSING_COUNTRY_MODE: _BILLING_TAX_MISSING_COUNTRY_MODE = "block"

    # Replaces the Stripe Radar rule that blocks payments when CH
    # appears on exactly one of (card issuer country, payload billing
    # country).
    # Future: coordinate disabling the Radar rule with this flag to
    # avoid a short double-block window.
    BILLING_BLOCK_CH_COUNTRY_MISMATCH: bool = True

    ACCOUNTING_BASE_URL: str | None = None
    CREDITS_PER_SEAT: int = 200
    SEAT_EXPIRY_DAYS: int = 365

    SENTRY_DSN: str | None = None
    SENTRY_TRACES_SAMPLE_RATE: Annotated[float, Field(ge=0, le=1)] = 0.1
    SENTRY_PROFILE_SESSION_SAMPLE_RATE: Annotated[float, Field(ge=0, le=1)] = 1.0

    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379

    MAX_INIT_ATTEMPTS: int = 3
    MAX_VERIFY_ATTEMPTS: int = 5
    INITIATE_LOCK_SECONDS: int = 3600  # 1 hour window for code requests
    VERIFY_LOCK_SECONDS: int = 900  # 15 minute window for code verification

    ENABLE_DISCOUNT: bool = False
    DISCOUNT_MONTHLY_ID: str = "monthly-special-launch-price"
    DISCOUNT_YEARLY_ID: str = "yearly-special-launch-price"
    # Must equal the coupons' redeem_by and be the last second of a month.
    # When set, DISCOUNT_MONTHLY_ID is a prefix.
    DISCOUNT_END_AT: AwareDatetime | None = None

    WELCOME_BONUS_CREDITS: Decimal = Decimal(100)
    ENABLE_WELCOME_BONUS: bool = True

    PAID_SUBSCRIPTION_DISCOUNT: Decimal = Decimal("0.5")
    # Pro discount applied to a course's virtual lab at creation time.
    COURSE_PRO_DISCOUNT: Decimal = Decimal("0.5")
    # Max live projects in one non-course virtual lab; no per-user cap. The
    # alias keeps deployments that still set MAX_PROJECTS_NUMBER working —
    # `extra="allow"` would otherwise swallow that key silently.
    MAX_PROJECTS_PER_VIRTUAL_LAB: int = Field(
        default=100,
        validation_alias=AliasChoices(
            "MAX_PROJECTS_PER_VIRTUAL_LAB", "MAX_PROJECTS_NUMBER"
        ),
    )
    PAGINATION_DEFAULT_PAGE_SIZE: int = 20
    PAGINATION_MAX_PAGE_SIZE: int = 100

    VLAB_SERVICE_NAME: str = "virtual-lab-svc"
    VLAB_SERVICE_ADMIN_GROUP: str = "/service/virtual-lab-svc/admin"
    ENTITYCORE_SERVICE_ADMIN_GROUP: str = "/service/entitycore/admin"

    # There's a single configuration set in staging and production with a static name
    AWS_SES_CONFIGURATION_SET: str = "main-ses-config"
    MULTIPLE_VLABS_ALLOWED_USER_ID: UUID4 = UUID(
        "16588c8b-ec88-4a49-a413-a0bb3a7b8541"
    )  # id of 'obi-virtual-lab' user in staging

    # PROD: "a713cff1-d67d-4f3f-9c28-a92fae3ddf30"

    @field_validator("DATABASE_URI", mode="before")
    @classmethod
    def build_db_connection(cls, v: str | None, values: ValidationInfo) -> Any:
        if isinstance(v, str):
            return v
        return PostgresDsn.build(
            scheme="postgresql+asyncpg",
            username=values.data.get("POSTGRES_USER"),
            password=values.data.get("POSTGRES_PASSWORD"),
            host=values.data.get("POSTGRES_HOST"),
            port=values.data.get("POSTGRES_PORT"),
            path=f"{values.data.get('POSTGRES_DB') or ''}",
        )

    @field_validator("ACCOUNTING_BASE_URL")
    @classmethod
    def ensure_accounting_base_url(
        cls, value: str | None, values: ValidationInfo
    ) -> Any:
        if value is None and values.data.get("DEPLOYMENT_ENV") not in [
            "development",
            "testing",
        ]:
            raise ValueError(
                "ACCOUNTING_BASE_URL should be set for non-local deployments"
            )
        return value

    # A Docker build without the build arg sets APP_VERSION/COMMIT_SHA to "": treat it as unset.
    @field_validator(
        "STRIPE_CREDIT_TAX_CODE", "APP_VERSION", "COMMIT_SHA", mode="before"
    )
    @classmethod
    def empty_to_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None

    @field_validator("BILLING_TAX_ENABLED_COUNTRIES")
    @classmethod
    def normalize_billing_tax_enabled_countries(cls, value: str) -> str:
        countries = [country.strip().upper() for country in value.split(",")]
        normalized = list(dict.fromkeys(country for country in countries if country))
        invalid_countries = [
            country
            for country in normalized
            if len(country) != 2 or not country.isalpha()
        ]
        if invalid_countries:
            raise ValueError(
                "BILLING_TAX_ENABLED_COUNTRIES must contain ISO 3166-1 alpha-2 "
                f"country codes: {', '.join(invalid_countries)}"
            )
        if not normalized:
            raise ValueError("BILLING_TAX_ENABLED_COUNTRIES cannot be empty")
        return ",".join(normalized)

    @field_validator("PAID_SUBSCRIPTION_DISCOUNT", "COURSE_PRO_DISCOUNT")
    @classmethod
    def validate_discount(cls, discount: Decimal) -> Decimal:
        if discount < Decimal(0) or Decimal(1) < discount:
            raise ValueError("Discount must be between 0 and 1")
        return discount

    @field_validator("DISCOUNT_END_AT")
    @classmethod
    def validate_discount_end(cls, end: AwareDatetime | None) -> AwareDatetime | None:
        # coupons count whole months, so only a month end lines up with them
        after = end and end.astimezone(timezone.utc) + timedelta(seconds=1)
        if after and (after.day, after.hour, after.minute, after.second) != (
            1,
            0,
            0,
            0,
        ):
            raise ValueError(
                "DISCOUNT_END_AT must be the last second of a month in UTC, "
                "e.g. 2027-12-31T23:59:59Z"
            )
        return end


settings = Settings()
