"""Private object storage adapters (plan §14, §15.7). No public URLs are ever produced.

The public interface is async. Neither backend has a native asyncio driver (local files; boto3 for S3), so each
adapter keeps a synchronous implementation (`_BlockingStore`) and `AsyncStorage` runs every call in a worker
thread. Streams are pulled chunk by chunk in the thread pool, so a large download never blocks the event loop.
"""

from __future__ import annotations

import os
import re
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from typing import Protocol

from anyio import to_thread
from starlette.concurrency import iterate_in_threadpool

from app.core.config import settings

_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_\-.]{0,400}$")


class StorageError(Exception):
    pass


class ObjectNotFound(StorageError):
    """The object does not exist (deleted, never written, or lost with an ephemeral disk). Retrying cannot help."""


def _check_key(key: str) -> str:
    if not _KEY_RE.match(key) or ".." in key or key.startswith("/"):
        raise StorageError("invalid object key")
    return key


class ObjectStorage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    async def get(self, key: str) -> bytes: ...
    async def stream(self, key: str, chunk_size: int = 65536) -> AsyncIterator[bytes]: ...
    async def exists(self, key: str) -> bool: ...
    async def delete(self, key: str) -> None: ...
    async def ping(self) -> bool: ...


class _BlockingStore(Protocol):
    """Synchronous backend contract (blocking I/O; only ever called from a worker thread)."""

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    def get(self, key: str) -> bytes: ...
    def stream(self, key: str, chunk_size: int = 65536) -> Iterator[bytes]: ...
    def exists(self, key: str) -> bool: ...
    def delete(self, key: str) -> None: ...
    def ping(self) -> bool: ...


class AsyncStorage:
    """Async facade over a blocking backend: every call runs in the thread pool."""

    def __init__(self, backend: _BlockingStore) -> None:
        self.backend = backend

    async def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        await to_thread.run_sync(self.backend.put, key, data, content_type)

    async def get(self, key: str) -> bytes:
        return await to_thread.run_sync(self.backend.get, key)

    async def stream(self, key: str, chunk_size: int = 65536) -> AsyncIterator[bytes]:
        # Opening the object (existence check / S3 GET) happens now, so "not found" surfaces before the response
        # starts; the chunks are then read lazily in the thread pool.
        chunks = await to_thread.run_sync(self.backend.stream, key, chunk_size)
        return iterate_in_threadpool(chunks)

    async def exists(self, key: str) -> bool:
        return await to_thread.run_sync(self.backend.exists, key)

    async def delete(self, key: str) -> None:
        await to_thread.run_sync(self.backend.delete, key)

    async def ping(self) -> bool:
        return await to_thread.run_sync(self.backend.ping)

    def __getattr__(self, name: str):  # backend test switches such as LocalStorage.fail_writes
        return getattr(self.backend, name)

    def __setattr__(self, name: str, value) -> None:  # type: ignore[no-untyped-def]
        if name == "backend":
            object.__setattr__(self, name, value)
        else:
            setattr(self.backend, name, value)


class LocalStorage:
    """Filesystem storage for development/tests. Files are created 0600 under a private directory."""

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.fail_writes = False

    def _path(self, key: str) -> Path:
        p = (self.root / _check_key(key)).resolve()
        if not str(p).startswith(str(self.root)):
            raise StorageError("path traversal")
        return p

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        if self.fail_writes:
            raise StorageError("simulated storage outage")
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = p.with_suffix(p.suffix + ".tmp")
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as exc:
            raise ObjectNotFound("object not found") from exc

    def stream(self, key: str, chunk_size: int = 65536) -> Iterator[bytes]:
        path = self._path(key)
        if not path.exists():
            raise StorageError("object not found")

        def _gen() -> Iterator[bytes]:
            with open(path, "rb") as fh:
                while chunk := fh.read(chunk_size):
                    yield chunk

        return _gen()

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def ping(self) -> bool:
        return self.root.exists()


class S3Storage:
    """Private S3-compatible bucket with server-side encryption."""

    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = settings.STORAGE_BUCKET
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.STORAGE_ENDPOINT,
            aws_access_key_id=settings.STORAGE_ACCESS_KEY,
            aws_secret_access_key=settings.STORAGE_SECRET_KEY,
            region_name=settings.STORAGE_REGION,
            config=Config(signature_version="s3v4", retries={"max_attempts": 3, "mode": "standard"},
                          connect_timeout=5, read_timeout=30,
                          s3={"addressing_style": settings.STORAGE_ADDRESSING_STYLE}),
        )

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        try:
            self.client.put_object(Bucket=self.bucket, Key=_check_key(key), Body=data, ContentType=content_type,
                                   ServerSideEncryption="AES256", ACL="private")
        except Exception as exc:
            raise StorageError(f"put failed: {type(exc).__name__}") from exc

    def get(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=_check_key(key))["Body"].read()
        except Exception as exc:
            code = str(getattr(exc, "response", {}).get("Error", {}).get("Code", ""))
            if type(exc).__name__ == "NoSuchKey" or code in ("NoSuchKey", "404", "NotFound"):
                raise ObjectNotFound("get failed: NoSuchKey") from exc
            raise StorageError(f"get failed: {type(exc).__name__}") from exc

    def stream(self, key: str, chunk_size: int = 65536) -> Iterator[bytes]:
        try:
            body = self.client.get_object(Bucket=self.bucket, Key=_check_key(key))["Body"]
        except Exception as exc:
            raise StorageError(f"get failed: {type(exc).__name__}") from exc
        return body.iter_chunks(chunk_size)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=_check_key(key))
            return True
        except Exception:
            return False

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=_check_key(key))

    def ping(self) -> bool:
        try:
            self.client.head_bucket(Bucket=self.bucket)
            return True
        except Exception:
            return False


_storage: ObjectStorage | None = None


def get_storage() -> ObjectStorage:
    global _storage
    if _storage is None:
        backend: _BlockingStore = (S3Storage() if settings.STORAGE_BACKEND == "s3"
                                   else LocalStorage(settings.STORAGE_LOCAL_PATH))
        _storage = AsyncStorage(backend)
    return _storage


def set_storage(storage: ObjectStorage | None) -> None:
    global _storage
    _storage = storage


def reset_storage() -> None:
    set_storage(None)
