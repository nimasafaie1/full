"""Small helpers for encrypting sensitive exports before Telegram delivery."""
from __future__ import annotations

import os
from pathlib import Path

from cryptography.fernet import Fernet


def _cipher(key: str | None = None) -> Fernet:
    raw = (key or os.getenv("BACKUP_ENCRYPTION_KEY", "")).strip()
    if not raw:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY is required for protected exports.")
    try:
        return Fernet(raw.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY is invalid.") from exc


def encrypt_file(source_path: str | os.PathLike, destination_path: str | os.PathLike) -> str:
    source = Path(source_path)
    destination = Path(destination_path)
    destination.write_bytes(_cipher().encrypt(source.read_bytes()))
    return str(destination)


def decrypt_file(source_path: str | os.PathLike, destination_path: str | os.PathLike) -> str:
    source = Path(source_path)
    destination = Path(destination_path)
    destination.write_bytes(_cipher().decrypt(source.read_bytes()))
    return str(destination)
