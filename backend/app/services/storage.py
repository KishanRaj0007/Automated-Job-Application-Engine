"""Blob storage. Files live in the database by default (works on hosts with an
ephemeral disk, e.g. Hugging Face Spaces / Render). Set STORAGE=local to keep
them on disk instead (Oracle VM / home server)."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from sqlalchemy.orm import Session

from ..config import settings
from ..models import StoredFile

BACKEND = os.environ.get("STORAGE", "db")


def save_file(db: Session, user_id: int | None, filename: str, data: bytes, mime: str) -> StoredFile:
    sha = hashlib.sha256(data).hexdigest()
    sf = StoredFile(user_id=user_id, filename=filename[:300], mime=mime or "application/octet-stream", size=len(data), sha256=sha)
    if BACKEND == "local":
        root = Path(settings.data_dir) / "files" / str(user_id or 0)
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{sha[:16]}_{Path(filename).name}"
        path.write_bytes(data)
        sf.backend = "local"
        sf.path = str(path)
    else:
        sf.backend = "db"
        sf.data = data
    db.add(sf)
    db.flush()
    return sf


def read_file(sf: StoredFile) -> bytes:
    if sf.backend == "local" and sf.path:
        return Path(sf.path).read_bytes()
    return sf.data or b""


def delete_file(db: Session, sf: StoredFile | None) -> None:
    if sf is None:
        return
    if sf.backend == "local" and sf.path:
        try:
            Path(sf.path).unlink(missing_ok=True)
        except OSError:
            pass
    db.delete(sf)
