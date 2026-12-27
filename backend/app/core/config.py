from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    app_name: str = "Cafe Management API"
    app_version: str = "1.0.0"
    api_prefix: str = "/api/v1"
    frontend_base_url: str = "http://localhost:5173"
    cors_origins: str = "http://localhost:5173"
    log_level: str = "INFO"

    database_url: str = (
        "mysql+pymysql://cafe_user:cafe_dev_password@localhost:3306/cafe_db?charset=utf8mb4"
    )

    # Auth
    auth_mode: Literal["mock", "cognito"] = "mock"
    jwt_secret: str = Field(
        default="dev_only_replace_with_64_char_random_hex_jwt_secret_000000000001",
        min_length=32,
    )
    jwt_expire_minutes: int = Field(default=720, ge=5, le=10080)
    qr_encryption_secret: str = Field(
        default="dev_only_replace_with_64_char_random_hex_qr_secret_0000000000002",
        min_length=32,
    )

    aws_region: str = "ap-south-1"
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""

    # Storage
    storage_mode: Literal["local", "s3"] = "local"
    local_upload_dir: str = "./uploads"
    max_upload_size_bytes: int = Field(default=5 * 1024 * 1024, ge=65536)
    s3_bucket_name: str = ""
    s3_public_base_url: str = ""

    # Realtime
    realtime_mode: Literal["polling", "apigw"] = "polling"
    apigw_ws_endpoint_url: str = ""

    # Payments (Razorpay)
    payments_mode: Literal["mock", "sandbox", "live"] = "mock"
    razorpay_key_id: str = ""
    razorpay_key_secret: str = ""
    razorpay_webhook_secret: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @field_validator("frontend_base_url")
    @classmethod
    def strip_trailing_slash(cls, v: str) -> str:
        return v.rstrip("/")

    @model_validator(mode="after")
    def refuse_dev_defaults_in_production(self) -> "Settings":
        if self.environment == "production":
            if self.jwt_secret.startswith("dev_only_"):
                raise ValueError("JWT_SECRET must not use the development default in production.")
            if self.qr_encryption_secret.startswith("dev_only_"):
                raise ValueError(
                    "QR_ENCRYPTION_SECRET must not use the development default in production."
                )
            if self.auth_mode == "cognito" and (
                not self.cognito_user_pool_id or not self.cognito_app_client_id
            ):
                raise ValueError("Cognito pool/client IDs are required when AUTH_MODE=cognito.")
            if self.storage_mode == "s3" and not self.s3_bucket_name:
                raise ValueError("S3_BUCKET_NAME is required when STORAGE_MODE=s3.")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
