"""Reference implementations of the phone protocol rules used by Linux checks."""

from __future__ import annotations

import hashlib
from typing import Iterable


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_tlv(data: bytes, offset: int) -> tuple[int, int, int, int]:
    header = offset
    if offset >= len(data):
        raise ValueError("truncated tag")
    tag = data[offset]
    offset += 1
    if offset >= len(data):
        raise ValueError("truncated length")
    first = data[offset]
    offset += 1
    if first & 0x80 == 0:
        length = first
    else:
        count = first & 0x7F
        if count == 0 or count > 4 or offset + count > len(data):
            raise ValueError("bad length")
        length = 0
        for _ in range(count):
            length = (length << 8) | data[offset]
            offset += 1
    if offset + length > len(data):
        raise ValueError("truncated value")
    return tag, header, offset, length


def subject_public_key_info(cert_der: bytes) -> bytes:
    tag, _, value_start, length = read_tlv(cert_der, 0)
    if tag != 0x30:
        raise ValueError("certificate is not a sequence")
    cert_offset = value_start
    tag, _, tbs_start, tbs_len = read_tlv(cert_der, cert_offset)
    if tag != 0x30:
        raise ValueError("tbs is not a sequence")
    tbs_offset = tbs_start
    tbs_end = tbs_start + tbs_len
    if tbs_offset < tbs_end and cert_der[tbs_offset] == 0xA0:
        _, _, _, _ = read_tlv(cert_der, tbs_offset)
        _, header, value, length = read_tlv(cert_der, tbs_offset)
        tbs_offset = value + length
    for _ in range(5):
        _, _, value, length = read_tlv(cert_der, tbs_offset)
        tbs_offset = value + length
    tag, header, value, length = read_tlv(cert_der, tbs_offset)
    if tag != 0x30:
        raise ValueError("spki is not a sequence")
    return cert_der[header : value + length]


def spki_pin_from_der(cert_der: bytes) -> str:
    return sha256_hex(subject_public_key_info(cert_der))


def recovery_encode(entropy: bytes, words: list[str]) -> str:
    if len(entropy) != 32:
        raise ValueError("entropy must be 32 bytes")
    bits = [(byte >> (7 - i)) & 1 for byte in entropy for i in range(8)]
    checksum = hashlib.sha256(entropy).digest()[0]
    bits.extend((checksum >> (7 - i)) & 1 for i in range(8))
    out = []
    for i in range(24):
        idx = 0
        for b in range(11):
            idx = (idx << 1) | bits[i * 11 + b]
        out.append(words[idx])
    return " ".join(out)


def recovery_decode(phrase: str, words: list[str]) -> bytes:
    parts = phrase.lower().split()
    if len(parts) != 24:
        raise ValueError("phrase must be 24 words")
    bits: list[int] = []
    for word in parts:
        idx = words.index(word)
        for b in reversed(range(11)):
            bits.append((idx >> b) & 1)
    entropy = bytearray(32)
    for i in range(32):
        value = 0
        for b in range(8):
            value = (value << 1) | bits[i * 8 + b]
        entropy[i] = value
    checksum = hashlib.sha256(bytes(entropy)).digest()[0]
    expected = [(checksum >> (7 - i)) & 1 for i in range(8)]
    if bits[256:264] != expected:
        raise ValueError("bad checksum")
    return bytes(entropy)


def receipts_match(needed: Iterable[str], receipts: list[dict], sha256: str) -> bool:
    required = set(needed)
    return all(
        any(item.get("destinationId") == dest and item.get("sha256") == sha256 for item in receipts)
        for dest in required
    )


def should_stop_for_stationary(elapsed: float, timeout: float, stationary_for: float | None, speed_mps: float | None) -> bool:
    if timeout <= 0 or elapsed < timeout or stationary_for is None or stationary_for < timeout:
        return False
    if speed_mps is None or speed_mps < 0 or speed_mps >= 0.7:
        return False
    return True


def oldest_unlocked_clip(trips: list[dict]) -> dict | None:
    best = None
    for trip in trips:
        for clip in trip.get("clips", []):
            if clip.get("locked") or clip.get("uploadState") == "deleted_local" or not clip.get("localPath"):
                continue
            if best is None or clip["startedAt"] < best["startedAt"]:
                best = clip
    return best
