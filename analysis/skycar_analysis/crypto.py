"""Open Skycar sealed objects on the owner's machine.

The phone writes the SKY1 envelope. The home server wraps that ciphertext
again with its storage key (SKYS) before writing disk. Analysis unwraps
both layers only when the owner supplies the matching local keys.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

PHONE_MAGIC = b"SKY1"
SERVER_MAGIC = b"SKYS"


class SealError(ValueError):
    """The sealed object could not be read or authenticated."""


def load_key_file(path: str | None, env_name: str, label: str) -> bytes:
    """Load a 32-byte key from a file or a hex environment variable."""
    if path:
        return _normalize_key(Path(path).read_bytes(), label)
    env = os.environ.get(env_name)
    if env:
        return _normalize_key(env.encode("ascii"), label)
    raise SealError(f"{label} required")


def load_archive_key(path: str | None = None) -> bytes:
    return load_key_file(path, "SKYCAR_ARCHIVE_KEY", "archive key")


def load_storage_key(path: str | None = None) -> bytes | None:
    if path:
        return load_key_file(path, "SKYCAR_STORAGE_KEY", "storage key")
    if os.environ.get("SKYCAR_STORAGE_KEY"):
        return load_key_file(None, "SKYCAR_STORAGE_KEY", "storage key")
    return None


def seal_object(plaintext: bytes, *, archive_key: bytes, object_id: uuid.UUID) -> bytes:
    """Seal plaintext in the phone SKY1 envelope."""
    content_key = os.urandom(32)
    nonce = os.urandom(12)
    wrap_nonce = os.urandom(12)
    aad = object_id.bytes
    body = AESGCM(content_key).encrypt(nonce, plaintext, aad)
    wrapped = AESGCM(archive_key).encrypt(wrap_nonce, content_key, aad)
    return PHONE_MAGIC + aad + nonce + wrap_nonce + wrapped + body


def seal_at_rest(storage_key: bytes, client_blob: bytes) -> bytes:
    """Wrap a client-sealed object the way the home server stores it."""
    nonce = os.urandom(12)
    return SERVER_MAGIC + nonce + AESGCM(storage_key).encrypt(nonce, client_blob, SERVER_MAGIC)


def open_stored(blob: bytes, archive_key: bytes, storage_key: bytes | None = None) -> bytes:
    """Return plaintext from a phone blob or a server-wrapped blob."""
    if blob.startswith(SERVER_MAGIC):
        if storage_key is None:
            raise SealError("server object needs the local storage key")
        blob = _open_at_rest(storage_key, blob)
    return open_object(blob, archive_key)


def open_object(blob: bytes, archive_key: bytes) -> bytes:
    if len(blob) < 4 + 16 + 12 + 12 + 32 + 16 + 16 or not blob.startswith(PHONE_MAGIC):
        raise SealError("sealed object is not a SKY1 envelope")
    offset = 4
    aad = blob[offset : offset + 16]
    offset += 16
    nonce = blob[offset : offset + 12]
    offset += 12
    wrap_nonce = blob[offset : offset + 12]
    offset += 12
    wrapped = blob[offset : offset + 48]
    offset += 48
    body = blob[offset:]
    try:
        content_key = AESGCM(archive_key).decrypt(wrap_nonce, wrapped, aad)
        return AESGCM(content_key).decrypt(nonce, body, aad)
    except Exception as exc:
        raise SealError("sealed object failed authentication") from exc


def _open_at_rest(storage_key: bytes, blob: bytes) -> bytes:
    if len(blob) < 4 + 12 + 16 or not blob.startswith(SERVER_MAGIC):
        raise SealError("stored object is not a SKYS envelope")
    nonce = blob[4:16]
    try:
        return AESGCM(storage_key).decrypt(nonce, blob[16:], SERVER_MAGIC)
    except Exception as exc:
        raise SealError("storage key did not open the server object") from exc


def _normalize_key(raw: bytes, label: str) -> bytes:
    # The home server writes exactly 32 raw bytes. Those bytes can include
    # values that look like ASCII whitespace, so a file of that length is
    # the key itself and must not be stripped.
    if len(raw) == 32:
        return bytes(raw)
    text = raw.strip()
    if len(text) == 32:
        return bytes(text)
    try:
        decoded = bytes.fromhex(text.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SealError(f"{label} must be 32 raw bytes or 64 hex characters") from exc
    if len(decoded) != 32:
        raise SealError(f"{label} must be 32 bytes")
    return decoded
