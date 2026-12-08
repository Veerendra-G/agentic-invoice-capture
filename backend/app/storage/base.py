import os
import uuid
from abc import ABC, abstractmethod
from pathlib import Path
from typing import BinaryIO, Optional

from app.config import Settings


class StorageBackend(ABC):
    """Abstract storage interface supporting local disk now and AWS S3 later."""

    @abstractmethod
    def save(self, filename: str, content: bytes) -> str:
        """Persist bytes and return a storage key/path."""

    @abstractmethod
    def read(self, storage_path: str) -> bytes:
        """Read bytes from storage."""

    @abstractmethod
    def exists(self, storage_path: str) -> bool:
        """Return True if the stored object exists."""

    @abstractmethod
    def delete(self, storage_path: str) -> None:
        """Remove an object from storage."""


class LocalStorageBackend(StorageBackend):
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _safe_resolve(self, storage_path: str) -> Path:
        target = (self.base_dir / storage_path).resolve()
        if not str(target).startswith(str(self.base_dir)):
            raise ValueError("Invalid storage path traversal attempt.")
        return target

    def save(self, filename: str, content: bytes) -> str:
        safe_name = os.path.basename(filename).replace(" ", "_")
        unique_key = f"{uuid.uuid4().hex}_{safe_name}"
        target = self._safe_resolve(unique_key)
        target.write_bytes(content)
        return unique_key

    def read(self, storage_path: str) -> bytes:
        target = self._safe_resolve(storage_path)
        if not target.exists():
            raise FileNotFoundError(f"Stored document not found: {storage_path}")
        return target.read_bytes()

    def exists(self, storage_path: str) -> bool:
        try:
            return self._safe_resolve(storage_path).exists()
        except ValueError:
            return False

    def delete(self, storage_path: str) -> None:
        target = self._safe_resolve(storage_path)
        if target.exists():
            target.unlink()

    def get_absolute_path(self, storage_path: str) -> Path:
        return self._safe_resolve(storage_path)


def get_storage_backend(settings: Optional[Settings] = None) -> StorageBackend:
    from app.config import get_settings

    cfg = settings or get_settings()
    if cfg.storage_backend == "s3":
        raise NotImplementedError(
            "S3 storage backend is configured as a future extension; set STORAGE_BACKEND=local."
        )
    return LocalStorageBackend(cfg.local_storage_dir)
