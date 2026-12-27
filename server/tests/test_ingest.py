from __future__ import annotations

import json
import os
import socket
import ssl
import tempfile
import threading
import time
import unittest
import uuid
from base64 import b64encode
from pathlib import Path

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from skycar.config import Config
from skycar.core import Ingest
from skycar.crypto import canonical_request, canonical_session, generate_storage_key, sha256_hex, write_secret_file
from skycar.server import SkycarHTTPServer


def free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


class Device:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.device_id = str(uuid.uuid4())
        self.public_pem = (
            self.key.public_key()
            .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
            .decode()
        )

    def sign(self, message: bytes) -> str:
        return b64encode(self.key.sign(message, ec.ECDSA(hashes.SHA256()))).decode()


class Client:
    def __init__(self, port: int, cert: Path):
        self.port = port
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        self.ctx.check_hostname = False
        self.ctx.verify_mode = ssl.CERT_NONE
        self.ctx.load_verify_locations(str(cert))

    def request(self, method: str, path: str, body: bytes = b"", headers: dict | None = None, tls12: bool = False):
        ctx = self.ctx
        if tls12:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            ctx.maximum_version = ssl.TLSVersion.TLSv1_2
            ctx.minimum_version = ssl.TLSVersion.TLSv1_2
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        raw = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        tls = ctx.wrap_socket(raw, server_hostname="localhost")
        hdrs = {"Host": "localhost", "Content-Length": str(len(body)), "Connection": "close"}
        hdrs.update(headers or {})
        lines = [f"{method} {path} HTTP/1.1"] + [f"{k}: {v}" for k, v in hdrs.items()]
        tls.sendall(("\r\n".join(lines) + "\r\n\r\n").encode() + body)
        data = b""
        while True:
            chunk = tls.recv(65536)
            if not chunk:
                break
            data += chunk
        tls.close()
        head, _, rest = data.partition(b"\r\n\r\n")
        status = int(head.split()[1])
        parsed = {}
        for line in head.decode().split("\r\n")[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                parsed[k.lower()] = v.strip()
        payload = {}
        if rest and parsed.get("content-type", "").startswith("application/json"):
            payload = json.loads(rest.decode())
        return status, payload, parsed, rest


class IngestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        from skycar.__main__ import init_local

        init_local(root)
        cls.port = free_port()
        cls.cfg = Config(
            listen_host="127.0.0.1",
            listen_port=cls.port,
            storage_root=root / "data",
            tls_cert=root / "tls.crt",
            tls_key=root / "tls.key",
            storage_key=root / "storage.key",
            replication="folder",
            replication_folder=root / "replica",
            local_dir=root,
        )
        write_secret_file(cls.cfg.storage_key, generate_storage_key() if not cls.cfg.storage_key.exists() else cls.cfg.storage_key.read_bytes())
        cls.ingest = Ingest(cls.cfg)
        cls.httpd = SkycarHTTPServer(cls.cfg, cls.ingest)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        time.sleep(0.1)
        cls.client = Client(cls.port, cls.cfg.tls_cert)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def pair_and_token(self):
        device = Device()
        code = self.ingest.issue_pairing_code()
        status, payload, _, _ = self.client.request(
            "POST",
            "/v1/pair",
            json.dumps(
                {
                    "device_id": device.device_id,
                    "pairing_code": code,
                    "device_public_key": device.public_pem,
                    "display_name": "test",
                }
            ).encode(),
            {"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200, payload)
        status, payload, _, _ = self.client.request(
            "POST",
            "/v1/session",
            json.dumps({"device_id": device.device_id}).encode(),
            {"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200, payload)
        challenge = payload["challenge"]
        status, payload, _, _ = self.client.request(
            "POST",
            "/v1/session",
            json.dumps(
                {
                    "device_id": device.device_id,
                    "challenge": challenge,
                    "signature": device.sign(canonical_session(device.device_id, challenge)),
                }
            ).encode(),
            {"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200, payload)
        return device, payload["access_token"]

    def signed(self, device: Device, token: str, method: str, path: str, body: bytes = b"", nonce: str | None = None, ts: int | None = None):
        timestamp = str(ts if ts is not None else int(time.time()))
        nonce = nonce or os.urandom(16).hex()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Skycar-Timestamp": timestamp,
            "X-Skycar-Nonce": nonce,
            "X-Skycar-Signature": device.sign(canonical_request(method, path, timestamp, nonce, body)),
            "Content-Type": "application/json" if body[:1] in (b"{", b"[") else "application/offset+octet-stream",
        }
        return self.client.request(method, path, body, headers)

    def test_health_has_no_secrets(self):
        status, payload, _, _ = self.client.request("GET", "/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True})

    def test_tls12_refused(self):
        with self.assertRaises(ssl.SSLError):
            self.client.request("GET", "/v1/health", tls12=True)

    def test_http_refused(self):
        raw = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        raw.sendall(b"GET /v1/health HTTP/1.1\r\nHost: localhost\r\n\r\n")
        try:
            data = raw.recv(64)
        except ConnectionResetError:
            data = b""
        raw.close()
        self.assertFalse(data.startswith(b"HTTP/1.1 200"))

    def test_upload_resume_receipt_and_replica(self):
        device, token = self.pair_and_token()
        trip_id = str(uuid.uuid4())
        clip_id = str(uuid.uuid4())
        blob = os.urandom(5000)
        digest = sha256_hex(blob)
        status, _, _, _ = self.signed(
            device,
            token,
            "PUT",
            f"/v1/trips/{trip_id}",
            json.dumps({"started_at": "2026-12-27T00:00:00Z"}).encode(),
        )
        self.assertEqual(status, 200)
        status, payload, _, _ = self.signed(
            device,
            token,
            "POST",
            "/v1/uploads",
            json.dumps(
                {
                    "object_kind": "clip",
                    "object_id": clip_id,
                    "trip_id": trip_id,
                    "sha256": digest,
                    "byte_size": len(blob),
                }
            ).encode(),
        )
        self.assertEqual(status, 201, payload)
        upload_id = payload["upload_id"]
        first, second = blob[:1200], blob[1200:]
        timestamp = str(int(time.time()))
        nonce = os.urandom(16).hex()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Skycar-Timestamp": timestamp,
            "X-Skycar-Nonce": nonce,
            "X-Skycar-Signature": device.sign(canonical_request("PATCH", f"/v1/uploads/{upload_id}", timestamp, nonce, first)),
            "Upload-Offset": "0",
            "Content-Type": "application/offset+octet-stream",
        }
        status, payload, hdrs, _ = self.client.request("PATCH", f"/v1/uploads/{upload_id}", first, headers)
        self.assertEqual(status, 204, payload)

        timestamp = str(int(time.time()))
        nonce = os.urandom(16).hex()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Skycar-Timestamp": timestamp,
            "X-Skycar-Nonce": nonce,
            "X-Skycar-Signature": device.sign(canonical_request("PATCH", f"/v1/uploads/{upload_id}", timestamp, nonce, second)),
            "Upload-Offset": "1200",
            "Content-Type": "application/offset+octet-stream",
        }
        status, payload, _, _ = self.client.request("PATCH", f"/v1/uploads/{upload_id}", second, headers)
        self.assertEqual(status, 204, payload)

        status, receipt, _, _ = self.signed(device, token, "POST", f"/v1/uploads/{upload_id}/complete", b"")
        self.assertEqual(status, 200, receipt)
        self.assertEqual(receipt["sha256"], digest)
        self.assertEqual(receipt["object_id"], clip_id)
        self.assertTrue(receipt.get("cloud_confirmed"))
        stored = self.ingest.ciphertext(clip_id)
        self.assertEqual(stored, blob)
        replica = Path(self.cfg.replication_folder) / f"{clip_id}.sealed"
        self.assertEqual(replica.read_bytes(), blob)

        status, again, _, _ = self.signed(
            device,
            token,
            "POST",
            "/v1/uploads",
            json.dumps(
                {
                    "object_kind": "clip",
                    "object_id": clip_id,
                    "trip_id": trip_id,
                    "sha256": digest,
                    "byte_size": len(blob),
                }
            ).encode(),
        )
        self.assertEqual(status, 200, again)
        self.assertTrue(again.get("stored"))
        self.assertEqual(again["receipt"]["sha256"], digest)

    def test_replay_and_stale_rejected(self):
        device, token = self.pair_and_token()
        trip_id = str(uuid.uuid4())
        body = json.dumps({"started_at": "2026-12-27T00:00:00Z"}).encode()
        nonce = os.urandom(16).hex()
        status, _, _, _ = self.signed(device, token, "PUT", f"/v1/trips/{trip_id}", body, nonce=nonce)
        self.assertEqual(status, 200)
        status, payload, _, _ = self.signed(device, token, "PUT", f"/v1/trips/{trip_id}", body, nonce=nonce)
        self.assertEqual(status, 409, payload)
        status, payload, _, _ = self.signed(
            device, token, "PUT", f"/v1/trips/{trip_id}", body, ts=int(time.time()) - 1000
        )
        self.assertEqual(status, 401, payload)

    def test_hash_mismatch_discards_partial(self):
        device, token = self.pair_and_token()
        object_id = str(uuid.uuid4())
        blob = b"ciphertext-bytes"
        status, payload, _, _ = self.signed(
            device,
            token,
            "POST",
            "/v1/uploads",
            json.dumps(
                {
                    "object_kind": "track_chunk",
                    "object_id": object_id,
                    "trip_id": str(uuid.uuid4()),
                    "sha256": "0" * 64,
                    "byte_size": len(blob),
                }
            ).encode(),
        )
        self.assertEqual(status, 201, payload)
        upload_id = payload["upload_id"]
        timestamp = str(int(time.time()))
        nonce = os.urandom(16).hex()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Skycar-Timestamp": timestamp,
            "X-Skycar-Nonce": nonce,
            "X-Skycar-Signature": device.sign(canonical_request("PATCH", f"/v1/uploads/{upload_id}", timestamp, nonce, blob)),
            "Upload-Offset": "0",
        }
        status, _, _, _ = self.client.request("PATCH", f"/v1/uploads/{upload_id}", blob, headers)
        self.assertEqual(status, 204)
        status, payload, _, _ = self.signed(device, token, "POST", f"/v1/uploads/{upload_id}/complete", b"")
        self.assertEqual(status, 422, payload)
        self.assertIsNone(self.ingest.ciphertext(object_id))

    def test_full_trip_fields_and_object_download(self):
        device, token = self.pair_and_token()
        trip_id = str(uuid.uuid4())
        clip_id = str(uuid.uuid4())
        blob = os.urandom(800)
        digest = sha256_hex(blob)
        trip = {
            "started_at": "2026-12-27T00:00:00Z",
            "ended_at": "2026-12-27T00:01:00Z",
            "start_reason": "manual",
            "end_reason": "manual",
            "distance_m": 120.0,
            "clip_count": 1,
            "video_gap_count": 1,
            "locked": True,
            "clips": [
                {
                    "clip_id": clip_id,
                    "duration_ms": 8000,
                    "locked": True,
                    "lock_reason": "manual",
                    "started_at": "2026-12-27T00:00:00Z",
                    "has_audio": False,
                }
            ],
        }
        status, _, _, _ = self.signed(device, token, "PUT", f"/v1/trips/{trip_id}", json.dumps(trip).encode())
        self.assertEqual(status, 200)
        status, payload, _, _ = self.signed(
            device,
            token,
            "POST",
            "/v1/uploads",
            json.dumps(
                {
                    "object_kind": "clip",
                    "object_id": clip_id,
                    "trip_id": trip_id,
                    "sha256": digest,
                    "byte_size": len(blob),
                }
            ).encode(),
        )
        self.assertEqual(status, 201, payload)
        upload_id = payload["upload_id"]
        timestamp = str(int(time.time()))
        nonce = os.urandom(16).hex()
        headers = {
            "Authorization": f"Bearer {token}",
            "X-Skycar-Timestamp": timestamp,
            "X-Skycar-Nonce": nonce,
            "X-Skycar-Signature": device.sign(canonical_request("PATCH", f"/v1/uploads/{upload_id}", timestamp, nonce, blob)),
            "Upload-Offset": "0",
            "Content-Type": "application/offset+octet-stream",
        }
        status, _, _, _ = self.client.request("PATCH", f"/v1/uploads/{upload_id}", blob, headers)
        self.assertEqual(status, 204)
        status, receipt, _, _ = self.signed(device, token, "POST", f"/v1/uploads/{upload_id}/complete", b"")
        self.assertEqual(status, 200, receipt)
        sidecar = json.loads((self.cfg.storage_root / "devices" / device.device_id / "trips" / trip_id / "clips" / f"{clip_id}.json").read_text())
        self.assertEqual(sidecar["duration_ms"], 8000)
        self.assertTrue(sidecar["locked"])
        status, _, hdrs, body = self.signed(device, token, "GET", f"/v1/objects/{clip_id}")
        self.assertEqual(status, 200)
        self.assertEqual(body, blob)
        self.assertEqual(hdrs.get("x-skycar-sha256"), digest)

    def test_pairing_code_is_single_use(self):
        device = Device()
        code = self.ingest.issue_pairing_code()
        body = {
            "device_id": device.device_id,
            "pairing_code": code,
            "device_public_key": device.public_pem,
        }
        status, _, _, _ = self.client.request("POST", "/v1/pair", json.dumps(body).encode(), {"Content-Type": "application/json"})
        self.assertEqual(status, 200)
        other = Device()
        body["device_id"] = other.device_id
        body["device_public_key"] = other.public_pem
        status, payload, _, _ = self.client.request("POST", "/v1/pair", json.dumps(body).encode(), {"Content-Type": "application/json"})
        self.assertEqual(status, 401, payload)


class ConfigEnvNameTests(unittest.TestCase):
    def test_init_writes_env_names_not_credentials(self):
        from skycar.__main__ import init_local
        from skycar.config import load_config

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            init_local(root)
            text = (root / "config.toml").read_text(encoding="utf-8")
            self.assertIn("s3_id_env", text)
            self.assertIn("s3_hmac_env", text)
            self.assertNotIn("s3_access_key_env", text)
            self.assertNotIn("s3_secret_key_env", text)
            cfg = load_config(str(root / "config.toml"))
            self.assertTrue(cfg.s3_id_env)
            self.assertTrue(cfg.s3_hmac_env)
            self.assertNotEqual(cfg.s3_id_env, cfg.s3_hmac_env)

    def test_legacy_env_name_keys_still_load(self):
        from skycar.config import load_config

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.toml"
            path.write_text(
                's3_access_key_env = "id_env"\n'
                's3_secret_key_env = "hmac_env"\n',
                encoding="utf-8",
            )
            cfg = load_config(str(path))
            self.assertEqual(cfg.s3_id_env, "id_env")
            self.assertEqual(cfg.s3_hmac_env, "hmac_env")


if __name__ == "__main__":
    unittest.main()
