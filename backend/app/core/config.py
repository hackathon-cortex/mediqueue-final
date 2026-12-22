"""Application settings loaded from environment variables."""

import ipaddress
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for HMS backend."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Roshan Multispeciality Hospital HMS"
    APP_ENV: str = "production"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = "dev-only-insecure-secret-change-in-production"
    SEED_DEFAULT_PASSWORD: str = ""
    MOCK_WEBHOOK_SECRET: str = "mock-only-webhook-secret-change-me"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    LOGIN_MAX_ATTEMPTS: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15
    OTP_RATE_LIMIT_MAX: int = 5
    OTP_RATE_LIMIT_WINDOW_SECONDS: int = 600
    LOGIN_RATE_LIMIT_MAX: int = 12
    LOGIN_RATE_LIMIT_WINDOW_SECONDS: int = 60
    BCRYPT_ROUNDS: int = 12

    DATABASE_URL: str = "postgresql+asyncpg://hms_user:hms_password@localhost:5432/hms_db"
    TEST_DATABASE_URL: str = ""
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 10
    DB_POOL_TIMEOUT: int = 10
    DB_POOL_RECYCLE: int = 1800

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    TRUSTED_PROXY_CIDRS: str = "127.0.0.1/32,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16"
    WS_TICKET_TTL_SECONDS: int = 30

    STORAGE_BACKEND: str = "local"
    FEATURE_RADIOLOGY_IMAGE_UPLOAD: bool = True
    MAX_UPLOAD_BYTES: int = 50 * 1024 * 1024
    LOCAL_STORAGE_PATH: str = "./uploads"
    S3_ENDPOINT_URL: str = "http://localhost:9000"
    S3_BUCKET: str = "hms-files"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"
    S3_REGION: str = "ap-south-1"

    PAYMENT_GATEWAY_PROVIDER: str = "mock"
    RAZORPAY_KEY_ID: str = ""
    RAZORPAY_KEY_SECRET: str = ""
    RAZORPAY_WEBHOOK_SECRET: str = ""

    WHATSAPP_PROVIDER: str = "mock"
    WHATSAPP_API_KEY: str = ""
    SMS_PROVIDER: str = "mock"
    CALL_PROVIDER: str = "mock"
    EMAIL_PROVIDER: str = "mock"
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 1025
    SMTP_FROM: str = "no-reply@roshanhospital.local"

    BIOMETRIC_DEVICE_API_KEY: str = "dev-biometric-key"

    SLOT_HOLD_MINUTES: int = 10
    WS_HEARTBEAT_SECONDS: int = 20
    WS_MAX_CONNECTIONS_PER_USER: int = 6
    ICU_ESCALATION_SECONDS: int = 120
    ICU_MONITOR_STALE_SECONDS: int = 180
    ICU_ESCALATION_REPEAT_SECONDS: int = 120
    ICU_FALLBACK_AFTER_ESCALATIONS: int = 2
    DEFAULT_CURRENCY: str = "INR"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @property
    def trusted_proxy_networks(
        self,
    ) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        """Parse TRUSTED_PROXY_CIDRS into ip_network objects."""
        nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for raw in self.TRUSTED_PROXY_CIDRS.split(","):
            cidr = raw.strip()
            if cidr:
                nets.append(ipaddress.ip_network(cidr, strict=False))
        return nets

    @model_validator(mode="after")
    def _validate_production_secrets(self) -> "Settings":
        """Fail closed at startup if insecure defaults are active in production."""
        env = (self.APP_ENV or "").strip().lower()
        if not env:
            raise ValueError("APP_ENV must be explicitly set (e.g. 'development' or 'production').")
        if env == "production":
            known_insecure = {
                "dev-only-insecure-secret-change-in-production",
                "change_me_dev_secret_key_32_chars_min",
                "change-me",
                "changeme",
                "secret",
            }
            sk = (self.SECRET_KEY or "").strip()
            if len(sk) < 32 or sk.lower() in known_insecure or "change_me" in sk.lower():
                raise ValueError(
                    "Production requires a non-default SECRET_KEY of at least 32 characters."
                )

            bio = (self.BIOMETRIC_DEVICE_API_KEY or "").strip().lower()
            if bio in {"", "dev-biometric-key", "change_me_biometric_device_key", "change-me"}:
                raise ValueError("Production requires a non-default BIOMETRIC_DEVICE_API_KEY.")

            if self.DEBUG:
                raise ValueError("DEBUG must be False when APP_ENV=production.")

            if self.PAYMENT_GATEWAY_PROVIDER.strip().lower() == "razorpay":
                rzp_id = (self.RAZORPAY_KEY_ID or "").strip()
                rzp_sec = (self.RAZORPAY_KEY_SECRET or "").strip()
                rzp_wh = (self.RAZORPAY_WEBHOOK_SECRET or "").strip()
                if (
                    not rzp_id
                    or not rzp_sec
                    or not rzp_wh
                    or "placeholder" in rzp_id.lower()
                    or "placeholder" in rzp_sec.lower()
                    or "placeholder" in rzp_wh.lower()
                ):
                    raise ValueError(
                        "Non-placeholder RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, and "
                        "RAZORPAY_WEBHOOK_SECRET are required for Razorpay in production."
                    )
        return self


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()


settings = get_settings()
