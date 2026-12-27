from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import boto3

from app.core.config import get_settings
from app.core.errors import AppError

ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}


@dataclass(frozen=True)
class StoredFile:
    storage_key: str
    url: str
    mime_type: str
    size_bytes: int


class FileStorage(ABC):
    @abstractmethod
    def save_image(self, data: bytes, content_type: str, folder: str = "menu") -> StoredFile:
        raise NotImplementedError

    @abstractmethod
    def delete(self, storage_key: str) -> None:
        raise NotImplementedError


def validate_image(data: bytes, content_type: str) -> str:
    ext = ALLOWED_IMAGE_TYPES.get(content_type.lower())
    if not ext:
        raise AppError(
            400,
            "UNSUPPORTED_MEDIA_TYPE",
            "Only JPEG, PNG, and WebP images are allowed.",
        )
    max_bytes = get_settings().max_upload_size_bytes
    if len(data) == 0:
        raise AppError(400, "EMPTY_FILE", "Uploaded image file is empty.")
    if len(data) > max_bytes:
        raise AppError(
            413,
            "FILE_TOO_LARGE",
            f"Image exceeds maximum allowed size of {max_bytes // (1024 * 1024)} MB.",
        )
    return ext


class LocalFileStorage(FileStorage):
    def __init__(self, base_dir: str) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def save_image(self, data: bytes, content_type: str, folder: str = "menu") -> StoredFile:
        ext = validate_image(data, content_type)
        key = f"{folder}/{uuid.uuid4().hex}{ext}"
        target = (self.base_dir / key).resolve()
        if not str(target).startswith(str(self.base_dir)):
            raise AppError(400, "INVALID_PATH", "Invalid storage path.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return StoredFile(
            storage_key=key,
            url=f"/uploads/{key}",
            mime_type=content_type.lower(),
            size_bytes=len(data),
        )

    def delete(self, storage_key: str) -> None:
        target = (self.base_dir / storage_key).resolve()
        if str(target).startswith(str(self.base_dir)) and target.exists():
            target.unlink()


class S3FileStorage(FileStorage):
    def __init__(self, bucket: str, region: str, public_base_url: str = "") -> None:
        self.bucket = bucket
        self.region = region
        self.public_base_url = public_base_url.rstrip("/")
        self.client = boto3.client("s3", region_name=region)

    def save_image(self, data: bytes, content_type: str, folder: str = "menu") -> StoredFile:
        ext = validate_image(data, content_type)
        key = f"{folder}/{uuid.uuid4().hex}{ext}"
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type.lower(),
            CacheControl="public, max-age=31536000, immutable",
        )
        url = (
            f"{self.public_base_url}/{key}"
            if self.public_base_url
            else f"https://{self.bucket}.s3.{self.region}.amazonaws.com/{key}"
        )
        return StoredFile(
            storage_key=key,
            url=url,
            mime_type=content_type.lower(),
            size_bytes=len(data),
        )

    def delete(self, storage_key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=storage_key)


def get_file_storage() -> FileStorage:
    settings = get_settings()
    if settings.storage_mode == "s3":
        return S3FileStorage(
            bucket=settings.s3_bucket_name,
            region=settings.aws_region,
            public_base_url=settings.s3_public_base_url,
        )
    return LocalFileStorage(settings.local_upload_dir)
