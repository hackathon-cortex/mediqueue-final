"""Pluggable object storage adapter (local disk dev fallback + S3/MinIO interface)."""

from pathlib import Path
from typing import Protocol

from app.core.config import settings


class StorageService(Protocol):
    """Interface for storing and retrieving radiology/clinical image blobs."""

    def save_bytes(self, object_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        """Persist bytes under object_key and return the storage URI."""
        ...

    def get_bytes(self, object_key: str) -> bytes:
        """Retrieve persisted bytes for object_key."""
        ...


class LocalStorageService:
    """Local filesystem storage used when STORAGE_BACKEND != 's3'."""

    def __init__(self, base_dir: str | None = None) -> None:
        self.base_path = Path(base_dir or settings.LOCAL_STORAGE_PATH).resolve()

    def save_bytes(self, object_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        safe_rel = Path(object_key.lstrip("/\\"))
        target = (self.base_path / safe_rel).resolve()
        if not str(target).startswith(str(self.base_path)):
            raise ValueError("Invalid object key path")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return f"local://{safe_rel.as_posix()}"

    def get_bytes(self, object_key: str) -> bytes:
        safe_rel = Path(object_key.lstrip("/\\"))
        target = (self.base_path / safe_rel).resolve()
        if not str(target).startswith(str(self.base_path)) or not target.exists():
            raise FileNotFoundError(object_key)
        return target.read_bytes()


class S3StorageService:
    """S3/MinIO storage wrapper behind STORAGE_BACKEND='s3' flag (falls back cleanly if boto3 absent)."""

    def __init__(self) -> None:
        self.bucket = settings.S3_BUCKET
        self.endpoint = settings.S3_ENDPOINT_URL
        self._client = None
        try:
            import boto3  # type: ignore[import-not-found]

            self._client = boto3.client(
                "s3",
                endpoint_url=settings.S3_ENDPOINT_URL,
                aws_access_key_id=settings.S3_ACCESS_KEY,
                aws_secret_access_key=settings.S3_SECRET_KEY,
                region_name=settings.S3_REGION,
            )
        except Exception:
            self._client = None

    def save_bytes(self, object_key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        if self._client is None:
            return LocalStorageService().save_bytes(object_key, data, content_type)
        self._client.put_object(
            Bucket=self.bucket,
            Key=object_key,
            Body=data,
            ContentType=content_type,
        )
        return f"s3://{self.bucket}/{object_key}"

    def get_bytes(self, object_key: str) -> bytes:
        if self._client is None:
            return LocalStorageService().get_bytes(object_key)
        obj = self._client.get_object(Bucket=self.bucket, Key=object_key)
        return bytes(obj["Body"].read())


def get_storage_service() -> StorageService:
    """Return active storage service controlled by STORAGE_BACKEND env flag."""
    if settings.STORAGE_BACKEND.lower() == "s3":
        return S3StorageService()
    return LocalStorageService()
