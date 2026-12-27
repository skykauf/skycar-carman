from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import os
from pathlib import Path
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

from .config import Config
from .crypto import sha256_hex


def replicate_object(cfg: Config, object_id: str, digest: str, ciphertext: bytes) -> None:
    if cfg.replication == "folder":
        dest = Path(cfg.replication_folder)
        dest.mkdir(parents=True, exist_ok=True)
        path = dest / f"{object_id}.sealed"
        path.write_bytes(ciphertext)
        if sha256_hex(path.read_bytes()) != digest:
            raise RuntimeError("folder replica hash mismatch")
        return
    if cfg.replication == "s3":
        _s3_put(cfg, object_id, digest, ciphertext)
        return
    raise RuntimeError("unknown replication mode")


def _s3_put(cfg: Config, object_id: str, digest: str, ciphertext: bytes) -> None:
    access = os.environ.get(cfg.s3_access_key_env, "")
    secret = os.environ.get(cfg.s3_secret_key_env, "")
    if not access or not secret:
        raise RuntimeError("s3 credentials missing from environment")
    endpoint = cfg.s3_endpoint.rstrip("/")
    parsed = urlparse(endpoint)
    host = parsed.netloc
    key = f"{object_id}.sealed"
    url = f"{endpoint}/{cfg.s3_bucket}/{quote(key)}"
    now = dt.datetime.now(dt.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(ciphertext).hexdigest()
    canonical_uri = f"/{cfg.s3_bucket}/{key}"
    headers = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "x-amz-meta-sha256": digest,
        "content-type": "application/octet-stream",
    }
    signed = ";".join(sorted(headers))
    canonical_headers = "".join(f"{k}:{headers[k]}\n" for k in sorted(headers))
    canonical_request = "\n".join(
        ["PUT", canonical_uri, "", canonical_headers, signed, payload_hash]
    )
    scope = f"{date_stamp}/{cfg.s3_region}/s3/aws4_request"
    string_to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical_request.encode()).hexdigest()]
    )
    signing_key = _sign(("AWS4" + secret).encode(), date_stamp)
    signing_key = _sign(signing_key, cfg.s3_region)
    signing_key = _sign(signing_key, "s3")
    signing_key = _sign(signing_key, "aws4_request")
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    auth = (
        f"AWS4-HMAC-SHA256 Credential={access}/{scope}, SignedHeaders={signed}, Signature={signature}"
    )
    req = Request(url, data=ciphertext, method="PUT")
    req.add_header("Authorization", auth)
    req.add_header("x-amz-content-sha256", payload_hash)
    req.add_header("x-amz-date", amz_date)
    req.add_header("x-amz-meta-sha256", digest)
    req.add_header("Content-Type", "application/octet-stream")
    with urlopen(req, timeout=60) as resp:
        if resp.status not in (200, 201):
            raise RuntimeError(f"s3 put failed: {resp.status}")
    if payload_hash != digest:
        raise RuntimeError("ciphertext hash mismatch")


def _sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode(), hashlib.sha256).digest()
