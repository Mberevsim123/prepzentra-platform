"""Private local quarantine for development and isolated workers.

Production must provide a private object-store adapter with equivalent semantics.
"""
import os
import re
import stat
import uuid
from pathlib import Path


class StorageUnavailable(Exception):
    pass


class LocalQuarantine:
    def __init__(self, directory: str):
        if not directory:
            raise StorageUnavailable("Quarantine storage is not configured")
        self.directory = Path(directory)
        try:
            info = self.directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid():
                raise StorageUnavailable("Quarantine directory must be private and owned by the service")
            if stat.S_IMODE(info.st_mode) & 0o077:
                raise StorageUnavailable("Quarantine directory must not be accessible to other users")
        except OSError as exc:
            raise StorageUnavailable("Quarantine storage is unavailable") from exc

    def _path(self, key: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", key):
            raise StorageUnavailable("Invalid storage key")
        return self.directory / key

    def create(self, data: bytes) -> str:
        key = uuid.uuid4().hex
        try:
            fd = os.open(self._path(key), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise StorageUnavailable("Unable to quarantine file") from exc
        return key

    def read(self, key: str, limit: int) -> bytes:
        try:
            fd = os.open(self._path(key), os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, "rb") as handle:
                data = handle.read(limit + 1)
            if len(data) > limit:
                raise StorageUnavailable("Quarantined file exceeds limit")
            return data
        except OSError as exc:
            raise StorageUnavailable("Quarantined file is unavailable") from exc

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageUnavailable("Unable to remove quarantined file") from exc
