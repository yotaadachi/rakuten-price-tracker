from __future__ import annotations

import os
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


class LockAlreadyHeldError(Exception):
    """Raised when another check job is already running."""


@dataclass(frozen=True)
class LockInfo:
    path: Path
    details: str


class FileLock(AbstractContextManager["FileLock"]):
    def __init__(self, path: Path) -> None:
        self.path = path
        self._acquired = False

    def __enter__(self) -> "FileLock":
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = (
            f"pid={os.getpid()}\n"
            f"started_at={datetime.now().isoformat(sep=' ', timespec='seconds')}\n"
        )
        try:
            fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise LockAlreadyHeldError(_read_lock_details(self.path)) from exc

        with os.fdopen(fd, "w", encoding="utf-8") as lock_file:
            lock_file.write(payload)
        self._acquired = True
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        if self._acquired:
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass
            self._acquired = False


def _read_lock_details(path: Path) -> str:
    try:
        details = path.read_text(encoding="utf-8").strip()
    except OSError:
        details = ""
    if not details:
        details = "lock file exists"
    return details
