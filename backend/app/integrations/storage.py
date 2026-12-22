"""Object storage abstraction: local disk (dev, tests) or Cloudflare R2 via S3 API."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings
from app.core.errors import BadRequest, NotFound


class StorageBackend(Protocol):
    name: str

    def put(self, key: str, data: bytes, *, content_type: str = "") -> str: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...


class LocalStorage:
    name = "local"

    def __init__(self, root: str) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if self.root.resolve() not in candidate.parents and candidate != self.root.resolve():
            raise BadRequest("Invalid storage key.")
        return candidate

    def put(self, key: str, data: bytes, *, content_type: str = "") -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def get(self, key: str) -> bytes:
        path = self._path(key)
        if not path.exists():
            raise NotFound("Stored object not found.")
        return path.read_bytes()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.exists():
            path.unlink()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()


class R2Storage:
    """Cloudflare R2 through the S3-compatible API (boto3 is an optional extra)."""

    name = "r2"

    def __init__(self, settings: Settings) -> None:
        if not (settings.r2_endpoint_url and settings.r2_bucket and settings.r2_access_key_id):
            raise BadRequest("R2 storage is not fully configured.")
        try:
            import boto3  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - optional dependency
            raise BadRequest(
                "The R2 storage driver needs boto3: pip install 'sfd-academy-api[storage]'."
            ) from exc
        self.bucket = settings.r2_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.r2_endpoint_url,
            aws_access_key_id=settings.r2_access_key_id,
            aws_secret_access_key=settings.r2_secret_access_key,
            region_name="auto",
        )

    def put(self, key: str, data: bytes, *, content_type: str = "") -> str:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type or "application/octet-stream",
        )
        return key

    def get(self, key: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=key)
        except Exception as exc:  # pragma: no cover - network path
            raise NotFound(f"Stored object not found: {key}") from exc
        return response["Body"].read()

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:  # pragma: no cover - network path
            return False


_STORAGE_CACHE: dict[tuple, StorageBackend] = {}


def get_storage(settings: Settings | None = None) -> StorageBackend:
    settings = settings or get_settings()
    if settings.storage_driver == "r2":
        key: tuple = ("r2", settings.r2_endpoint_url, settings.r2_bucket, settings.r2_access_key_id)
    else:
        key = ("local", settings.storage_local_root)
    backend = _STORAGE_CACHE.get(key)
    if backend is None:
        backend = (
            R2Storage(settings)
            if settings.storage_driver == "r2"
            else LocalStorage(settings.storage_local_root)
        )
        _STORAGE_CACHE[key] = backend
    return backend


def clear_storage_cache() -> None:
    """Test hook."""
    _STORAGE_CACHE.clear()
