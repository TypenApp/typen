"""
The Wrapped encryption key.

The 256-bit key lives in the OS keyring (service "Typen.Wrapped"), like the BYOK keys. A
protected copy is also kept in the data folder (`wrapped.key.bak`) so that data a user chose
to keep when uninstalling is never left unreadable if the keyring entry is lost:

  * Windows: wrapped with DPAPI, bound to the signed-in Windows account.
  * macOS / Linux: wrapped with a key derived from the account name and machine name. That is
    obfuscation, not secrecy: it exists so the file is not trivially readable, and the real
    protection is that the copy sits in the user's own private data folder.

Neither the key nor the backup can be used to delete anything; the store has no delete API.
"""

from __future__ import annotations

import base64
import contextlib
import getpass
import hashlib
import json
import logging
import os
import platform
import secrets
import sys
from pathlib import Path
from typing import Any, Final

log = logging.getLogger(__name__)

KEYRING_SERVICE_NAME: Final[str] = "Typen.Wrapped"
KEYRING_USERNAME: Final[str] = "data-key"
BACKUP_FILE_NAME: Final[str] = "wrapped.key.bak"
KEY_BYTES: Final[int] = 32


def key_id(key: bytes) -> str:
    """Short, non-reversible identifier so the store can tell which key encrypted a row."""
    return hashlib.sha256(b"typen-wrapped-key-id" + key).hexdigest()[:16]


def _keyring() -> Any:
    import keyring

    return keyring


# ----------------------------------------------------------------------------- wrapping


def _dpapi(data: bytes, *, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.windll.crypt32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None, None, None, None, 0, ctypes.byref(blob_out))
    if not ok:
        raise OSError("DPAPI call failed")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


def _derived_wrapping_key(salt: bytes) -> bytes:
    secret = f"typen-wrapped|{getpass.getuser()}|{platform.node()}".encode()
    return hashlib.scrypt(secret, salt=salt, n=2**14, r=8, p=1, dklen=32)


def wrap_key(key: bytes) -> dict[str, Any]:
    if sys.platform == "win32":
        with contextlib.suppress(OSError):
            return {"v": 1, "method": "dpapi", "blob": base64.b64encode(_dpapi(key, protect=True)).decode()}
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, nonce = secrets.token_bytes(16), secrets.token_bytes(12)
    blob = AESGCM(_derived_wrapping_key(salt)).encrypt(nonce, key, b"typen-wrapped-backup")
    return {
        "v": 1,
        "method": "scrypt",
        "salt": base64.b64encode(salt).decode(),
        "blob": base64.b64encode(nonce + blob).decode(),
    }


def unwrap_key(doc: dict[str, Any]) -> bytes:
    raw = base64.b64decode(str(doc["blob"]))
    if doc.get("method") == "dpapi":
        return _dpapi(raw, protect=False)
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt = base64.b64decode(str(doc["salt"]))
    return AESGCM(_derived_wrapping_key(salt)).decrypt(raw[:12], raw[12:], b"typen-wrapped-backup")


# ----------------------------------------------------------------------------- manager


class WrappedKeyManager:
    """Fetches (or creates) the Wrapped key; never exposes any way to destroy it."""

    def __init__(self, data_dir: Path, *, use_memory_backend: bool = False) -> None:
        self._backup_path = Path(data_dir) / BACKUP_FILE_NAME
        self._use_memory = use_memory_backend
        self._key: bytes | None = None

    @property
    def backup_path(self) -> Path:
        return self._backup_path

    def _read_keyring(self) -> bytes | None:
        if self._use_memory:
            return None
        try:
            value = _keyring().get_password(KEYRING_SERVICE_NAME, KEYRING_USERNAME)
        except Exception:
            return None
        if not value:
            return None
        try:
            key = base64.b64decode(value)
        except ValueError:
            return None
        return key if len(key) == KEY_BYTES else None

    def _store_keyring(self, key: bytes) -> None:
        if self._use_memory:
            return
        with contextlib.suppress(Exception):
            _keyring().set_password(KEYRING_SERVICE_NAME, KEYRING_USERNAME, base64.b64encode(key).decode())

    def _read_backup(self) -> bytes | None:
        try:
            doc = json.loads(self._backup_path.read_text(encoding="utf-8"))
            key = unwrap_key(doc)
        except Exception:
            return None
        return key if len(key) == KEY_BYTES else None

    def _write_backup(self, key: bytes) -> None:
        try:
            self._backup_path.parent.mkdir(parents=True, exist_ok=True)
            self._backup_path.write_text(json.dumps(wrap_key(key)), encoding="utf-8")
            with contextlib.suppress(OSError):
                os.chmod(self._backup_path, 0o600)
        except OSError:
            log.debug("could not write the Wrapped key backup", exc_info=True)

    def get_key(self) -> bytes:
        """The key, restoring it from the keyring or the protected backup, else creating it."""
        if self._key is not None:
            return self._key
        key = self._read_keyring()
        if key is None:
            key = self._read_backup()
            if key is not None:
                log.info("Wrapped key restored from the data-folder backup")
                self._store_keyring(key)
        if key is None:
            key = secrets.token_bytes(KEY_BYTES)
            self._store_keyring(key)
        if not self._backup_path.exists():
            self._write_backup(key)
        self._key = key
        return key
