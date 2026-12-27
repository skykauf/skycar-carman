from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


MAGIC = b"SKYS"


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_secret(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_pairing_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def new_token() -> str:
    return secrets.token_urlsafe(32)


def new_challenge() -> str:
    return secrets.token_hex(16)


def load_public_key(raw: str):
    text = raw.strip()
    if "BEGIN PUBLIC KEY" in text:
        return serialization.load_pem_public_key(text.encode("utf-8"))
    blob = _b64(text)
    if len(blob) == 65 and blob[0] == 0x04:
        return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), blob)
    return serialization.load_der_public_key(blob)


def public_key_pem(key) -> str:
    return key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode("ascii")


def verify_signature(public_key, message: bytes, signature: bytes) -> bool:
    try:
        public_key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False
    except Exception:
        return False


def canonical_request(method: str, path: str, timestamp: str, nonce: str, body: bytes) -> bytes:
    return f"{method.upper()}\n{path}\n{timestamp}\n{nonce}\n{sha256_hex(body)}".encode("utf-8")


def canonical_session(device_id: str, challenge: str) -> bytes:
    return f"SESSION\n{device_id}\n{challenge}".encode("utf-8")


def generate_storage_key() -> bytes:
    return AESGCM.generate_key(bit_length=256)


def write_secret_file(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    os.chmod(path, 0o600)


def read_storage_key(path: Path) -> bytes:
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError("storage key must be 32 bytes")
    return key


def seal_at_rest(storage_key: bytes, plaintext: bytes) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(storage_key).encrypt(nonce, plaintext, MAGIC)


def open_at_rest(storage_key: bytes, blob: bytes) -> bytes:
    if not blob.startswith(MAGIC) or len(blob) < 4 + 12 + 16:
        raise ValueError("stored object is not sealed")
    nonce = blob[4:16]
    return AESGCM(storage_key).decrypt(nonce, blob[16:], MAGIC)


def _b64(text: str) -> bytes:
    import base64

    pad = "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text + pad, validate=False)
    except Exception:
        return base64.urlsafe_b64decode(text + pad)


def spki_pin(cert_pem: bytes) -> str:
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    cert = x509.load_pem_x509_certificate(cert_pem)
    spki = cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(spki).hexdigest()
