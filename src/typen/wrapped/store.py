"""
Encrypted, append-only storage for Typen Wrapped.

One SQLite file (`wrapped.sqlite3`) in the data folder, separate from the settings database,
holding one AES-256-GCM encrypted JSON blob per UTC year. The blob is authenticated with the
year as associated data, so rows cannot be swapped between years.

There is deliberately no delete, clear or reset anywhere in this class (or the service on top
of it), and `write_year` refuses to write anything that is smaller than what is stored: data
can only ever grow. The honest limit is stated in the product copy: the file is on the user's
own computer, so the uninstaller's "erase everything" option or deleting the data folder by
hand removes it.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from typen.wrapped.accumulator import YearAccumulator
from typen.wrapped.keys import key_id

__all__ = ["WrappedLocked", "WrappedStore"]


class WrappedLocked(Exception):
    """A stored year cannot be decrypted with the available key."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS wrapped_years (
    year INTEGER PRIMARY KEY,
    key_id TEXT NOT NULL,
    blob BLOB NOT NULL,
    total_words INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS wrapped_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def _aad(year: int) -> bytes:
    return f"typen-wrapped:{year}".encode()


class WrappedStore:
    def __init__(self, path: Path, key_provider: Callable[[], bytes]) -> None:
        self._path = Path(path)
        self._key_provider = key_provider
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._path, timeout=10.0)
        try:
            conn.execute("PRAGMA journal_mode=WAL")
        except sqlite3.DatabaseError:
            pass
        return conn

    # ------------------------------------------------------------------ years

    def years(self) -> list[int]:
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute("SELECT year FROM wrapped_years ORDER BY year").fetchall()
        return [int(r[0]) for r in rows]

    def stored_total_words(self, year: int) -> int:
        """Total words in a year without decrypting it (a plain, non-secret counter)."""
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT total_words FROM wrapped_years WHERE year = ?", (year,)).fetchone()
        return int(row[0]) if row else 0

    def read_year(self, year: int) -> YearAccumulator | None:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT blob FROM wrapped_years WHERE year = ?", (year,)).fetchone()
        if row is None:
            return None
        blob = bytes(row[0])
        try:
            plain = AESGCM(self._key_provider()).decrypt(blob[:12], blob[12:], _aad(year))
        except (InvalidTag, ValueError) as exc:
            raise WrappedLocked(f"Wrapped {year} cannot be decrypted with the current key") from exc
        return YearAccumulator.from_dict(json.loads(plain))

    def write_year(self, year: int, acc: YearAccumulator) -> None:
        """Store `acc` for `year`. Raises ValueError if it would lose data."""
        if acc.year != year:
            raise ValueError("accumulator year does not match")
        key = self._key_provider()
        nonce = secrets.token_bytes(12)
        blob = nonce + AESGCM(key).encrypt(nonce, json.dumps(acc.to_dict()).encode(), _aad(year))
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT total_words FROM wrapped_years WHERE year = ?", (year,)).fetchone()
            if row is not None and acc.total_words < int(row[0]):
                raise ValueError("refusing to write less data than is already stored")
            conn.execute(
                "INSERT OR REPLACE INTO wrapped_years (year, key_id, blob, total_words, updated_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (year, key_id(key), blob, acc.total_words, time.time()),
            )
            conn.commit()

    # ------------------------------------------------------------------- meta

    def get_meta(self, name: str) -> str | None:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute("SELECT value FROM wrapped_meta WHERE key = ?", (name,)).fetchone()
        return str(row[0]) if row else None

    def set_meta(self, name: str, value: str) -> None:
        with self._lock, closing(self._connect()) as conn:
            conn.execute("INSERT OR REPLACE INTO wrapped_meta (key, value) VALUES (?, ?)", (name, value))
            conn.commit()
