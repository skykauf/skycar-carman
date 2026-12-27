"""Seal and open Skycar objects on the owner's machine.

The home server stores client ciphertext and does not hold the archive key.
Analysis decrypts only after the owner supplies that key from a local file
or environment variable. The key is never written into results.
"""

from __future__ import annotations

import os
import struct
import uuid
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"SKYC"
VERSION = 1
# Used when an object was sealed on the phone before a destination id existed.
LOCAL_DESTINATION = uuid.UUID("00000000-0000-0000-0000-000000000000")


class SealError(ValueError):
    """The sealed object could not be read or authenticated."""


@dataclass(frozen=True)
class SealedHeader:
    object_id: uuid.UUID
    destination_id: uuid.UUID
    nonce: bytes
    wrapped_key: bytes


def load_archive_key(path: str | None = None) -> bytes:
    """Load a 32-byte archive key from a file or ``SKYCAR_ARCHIVE_KEY``.

    The file may contain raw bytes or 64 hex characters. The environment
    variable, when set, is hex. Neither source is copied into output.
    """
    if path:
        raw = Path(path).read_bytes()
        return _normalize_key(raw)
    env = os.environ.get("SKYCAR_ARCHIVE_KEY")
    if env:
        return _normalize_key(env.encode("ascii"))
    raise SealError("archive key required: pass --archive-key or set SKYCAR_ARCHIVE_KEY")


def seal_object(
    plaintext: bytes,
    *,
    archive_key: bytes,
    object_id: uuid.UUID,
    destination_id: uuid.UUID | None = None,
) -> bytes:
    """Seal plaintext the way the phone does before upload."""
    destination_id = destination_id or LOCAL_DESTINATION
    content_key = os.urandom(32)
    nonce = os.urandom(12)
    aad = _aad(object_id, destination_id)
    ciphertext = AESGCM(content_key).encrypt(nonce, plaintext, aad)
    wrapped = _wrap_key(archive_key, content_key, object_id)
    header = (
        MAGIC
        + bytes([VERSION])
        + object_id.bytes
        + destination_id.bytes
        + nonce
        + struct.pack(">H", len(wrapped))
        + wrapped
    )
    return header + ciphertext


def open_object(blob: bytes, archive_key: bytes) -> tuple[SealedHeader, bytes]:
    """Authenticate and decrypt a sealed object. Raises SealError on failure."""
    header, ciphertext = _parse(blob)
    content_key = _unwrap_key(archive_key, header.wrapped_key, header.object_id)
    aad = _aad(header.object_id, header.destination_id)
    try:
        plaintext = AESGCM(content_key).decrypt(header.nonce, ciphertext, aad)
    except Exception as exc:  # cryptography raises InvalidTag
        raise SealError("sealed object failed authentication") from exc
    return header, plaintext


def _normalize_key(raw: bytes) -> bytes:
    text = raw.strip()
    if len(text) == 32 and not _looks_hex(text):
        return text
    try:
        decoded = bytes.fromhex(text.decode("ascii"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise SealError("archive key must be 32 raw bytes or 64 hex characters") from exc
    if len(decoded) != 32:
        raise SealError("archive key must be 32 bytes")
    return decoded


def _looks_hex(raw: bytes) -> bool:
    if len(raw) != 64:
        return False
    try:
        bytes.fromhex(raw.decode("ascii"))
    except (UnicodeDecodeError, ValueError):
        return False
    return True


def _aad(object_id: uuid.UUID, destination_id: uuid.UUID) -> bytes:
    return object_id.bytes + destination_id.bytes


def _wrap_key(archive_key: bytes, content_key: bytes, object_id: uuid.UUID) -> bytes:
    nonce = os.urandom(12)
    wrapped = AESGCM(archive_key).encrypt(nonce, content_key, object_id.bytes)
    return nonce + wrapped


def _unwrap_key(archive_key: bytes, wrapped: bytes, object_id: uuid.UUID) -> bytes:
    if len(wrapped) < 12 + 16:
        raise SealError("wrapped content key is truncated")
    nonce, body = wrapped[:12], wrapped[12:]
    try:
        key = AESGCM(archive_key).decrypt(nonce, body, object_id.bytes)
    except Exception as exc:
        raise SealError("archive key did not unwrap the content key") from exc
    if len(key) != 32:
        raise SealError("unwrapped content key has the wrong length")
    return key


def _parse(blob: bytes) -> tuple[SealedHeader, bytes]:
    if len(blob) < 4 + 1 + 16 + 16 + 12 + 2:
        raise SealError("sealed object is truncated")
    if blob[:4] != MAGIC:
        raise SealError("sealed object is missing the SKYC header")
    if blob[4] != VERSION:
        raise SealError(f"unsupported sealed object version {blob[4]}")
    object_id = uuid.UUID(bytes=blob[5:21])
    destination_id = uuid.UUID(bytes=blob[21:37])
    nonce = blob[37:49]
    (wrapped_len,) = struct.unpack(">H", blob[49:51])
    start = 51
    end = start + wrapped_len
    if end > len(blob):
        raise SealError("wrapped content key is truncated")
    header = SealedHeader(object_id, destination_id, nonce, blob[start:end])
    return header, blob[end:]
