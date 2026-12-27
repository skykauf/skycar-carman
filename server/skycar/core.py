from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import Config
from .crypto import (
    canonical_request,
    canonical_session,
    hash_secret,
    load_public_key,
    new_challenge,
    new_pairing_code,
    new_token,
    open_at_rest,
    public_key_pem,
    read_storage_key,
    seal_at_rest,
    sha256_file,
    sha256_hex,
    verify_signature,
)
from .db import connect
from .replicate import replicate_object


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    return (dt or utcnow()).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class Ingest:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self.cfg.storage_root.mkdir(parents=True, exist_ok=True)
        (self.cfg.storage_root / "tmp").mkdir(exist_ok=True)
        (self.cfg.storage_root / "devices").mkdir(exist_ok=True)
        self.db = connect(self.cfg.db_path)
        self.lock = threading.Lock()
        self.storage_key = read_storage_key(self.cfg.storage_key)

    def issue_pairing_code(self) -> str:
        code = new_pairing_code()
        expires = int(time.time()) + 600
        with self.lock:
            self.db.execute(
                "INSERT INTO pairing_codes(code_hash, expires_at, used) VALUES (?, ?, 0)",
                (hash_secret(code), expires),
            )
            self.db.commit()
        return code

    def pair(self, body: dict) -> tuple[int, dict]:
        device_id = str(body.get("device_id") or "")
        code = str(body.get("pairing_code") or "")
        raw_key = str(body.get("device_public_key") or "")
        name = str(body.get("display_name") or "iPhone")
        try:
            uuid.UUID(device_id)
            key = load_public_key(raw_key)
        except Exception:
            return 400, {"error": "invalid_pair_request"}
        now = int(time.time())
        with self.lock:
            row = self.db.execute(
                "SELECT used, expires_at FROM pairing_codes WHERE code_hash = ?",
                (hash_secret(code),),
            ).fetchone()
            if not row or row["used"] or row["expires_at"] < now:
                return 401, {"error": "pairing_code_rejected"}
            self.db.execute("UPDATE pairing_codes SET used = 1 WHERE code_hash = ?", (hash_secret(code),))
            self.db.execute(
                """INSERT INTO devices(device_id, public_key_pem, display_name, paired_at, revoked)
                   VALUES (?, ?, ?, ?, 0)
                   ON CONFLICT(device_id) DO UPDATE SET
                     public_key_pem = excluded.public_key_pem,
                     display_name = excluded.display_name,
                     paired_at = excluded.paired_at,
                     revoked = 0""",
                (device_id, public_key_pem(key), name, iso()),
            )
            self.db.commit()
        return 200, {"device_id": device_id, "paired_at": iso()}

    def session(self, body: dict) -> tuple[int, dict]:
        device_id = str(body.get("device_id") or "")
        device = self._device(device_id)
        if not device:
            return 401, {"error": "unknown_device"}
        if "challenge" not in body:
            challenge = new_challenge()
            with self.lock:
                self.db.execute(
                    "INSERT INTO challenges(challenge, device_id, expires_at, used) VALUES (?, ?, ?, 0)",
                    (challenge, device_id, int(time.time()) + 120),
                )
                self.db.commit()
            return 200, {"challenge": challenge, "expires_in": 120}
        challenge = str(body.get("challenge") or "")
        signature = _decode_sig(body.get("signature") or "")
        with self.lock:
            row = self.db.execute(
                "SELECT device_id, expires_at, used FROM challenges WHERE challenge = ?",
                (challenge,),
            ).fetchone()
            if not row or row["used"] or row["device_id"] != device_id or row["expires_at"] < int(time.time()):
                return 401, {"error": "challenge_rejected"}
            key = load_public_key(device["public_key_pem"])
            if not verify_signature(key, canonical_session(device_id, challenge), signature):
                return 401, {"error": "challenge_signature_rejected"}
            self.db.execute("UPDATE challenges SET used = 1 WHERE challenge = ?", (challenge,))
            token = new_token()
            expires = int(time.time()) + 900
            self.db.execute(
                "INSERT INTO tokens(token_hash, device_id, expires_at) VALUES (?, ?, ?)",
                (hash_secret(token), device_id, expires),
            )
            self.db.commit()
        return 200, {"access_token": token, "token_type": "Bearer", "expires_in": 900}

    def authenticate(self, method: str, path: str, headers: dict, body: bytes) -> tuple[str | None, tuple[int, dict] | None]:
        auth = headers.get("authorization", "")
        if not auth.lower().startswith("bearer "):
            return None, (401, {"error": "missing_token"})
        token = auth.split(" ", 1)[1].strip()
        timestamp = headers.get("x-skycar-timestamp", "")
        nonce = headers.get("x-skycar-nonce", "")
        signature = _decode_sig(headers.get("x-skycar-signature", ""))
        try:
            ts = int(timestamp)
        except ValueError:
            return None, (401, {"error": "bad_timestamp"})
        if abs(int(time.time()) - ts) > 300:
            return None, (401, {"error": "stale_timestamp"})
        if len(nonce) < 16:
            return None, (401, {"error": "bad_nonce"})
        with self.lock:
            tok = self.db.execute(
                "SELECT device_id, expires_at FROM tokens WHERE token_hash = ?",
                (hash_secret(token),),
            ).fetchone()
            if not tok or tok["expires_at"] < int(time.time()):
                return None, (401, {"error": "invalid_token"})
            device = self._device(tok["device_id"])
            if not device:
                return None, (401, {"error": "device_revoked"})
            seen = self.db.execute(
                "SELECT 1 FROM nonces WHERE device_id = ? AND nonce = ?",
                (device["device_id"], nonce),
            ).fetchone()
            if seen:
                return None, (409, {"error": "nonce_reuse"})
            key = load_public_key(device["public_key_pem"])
            if not verify_signature(key, canonical_request(method, path, timestamp, nonce, body), signature):
                return None, (401, {"error": "bad_signature"})
            self.db.execute(
                "INSERT INTO nonces(device_id, nonce, seen_at) VALUES (?, ?, ?)",
                (device["device_id"], nonce, int(time.time())),
            )
            cutoff = int(time.time()) - 600
            self.db.execute("DELETE FROM nonces WHERE seen_at < ?", (cutoff,))
            self.db.commit()
            return device["device_id"], None

    def upsert_trip(self, device_id: str, trip_id: str, body: dict) -> tuple[int, dict]:
        body = dict(body)
        body["trip_id"] = trip_id
        body["device_id"] = device_id
        with self.lock:
            self.db.execute(
                """INSERT INTO trips(trip_id, device_id, started_at, ended_at, upload_state, payload)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(trip_id) DO UPDATE SET
                     started_at = excluded.started_at,
                     ended_at = excluded.ended_at,
                     upload_state = excluded.upload_state,
                     payload = excluded.payload""",
                (
                    trip_id,
                    device_id,
                    body.get("started_at"),
                    body.get("ended_at"),
                    body.get("upload_state") or "queued",
                    json.dumps(body),
                ),
            )
            self.db.commit()
        self._write_trip_json(device_id, trip_id, body)
        self._refresh_clip_sidecars(device_id, trip_id)
        return 200, {"trip_id": trip_id}

    def put_manifest(self, device_id: str, trip_id: str, body: dict) -> tuple[int, dict]:
        with self.lock:
            self.db.execute(
                """INSERT INTO manifests(trip_id, device_id, payload) VALUES (?, ?, ?)
                   ON CONFLICT(trip_id) DO UPDATE SET payload = excluded.payload""",
                (trip_id, device_id, json.dumps(body)),
            )
            self.db.commit()
        path = self._trip_dir(device_id, trip_id) / "manifest.json"
        path.write_text(json.dumps(body, indent=2), encoding="utf-8")
        self._refresh_clip_sidecars(device_id, trip_id)
        return 200, {"trip_id": trip_id, "confirmed": self._trip_confirmed(device_id, trip_id)}

    def put_events(self, device_id: str, trip_id: str, body: dict | list) -> tuple[int, dict]:
        events = body if isinstance(body, list) else body.get("events", [])
        trip_dir = self._trip_dir(device_id, trip_id)
        lines = []
        with self.lock:
            for event in events:
                event_id = str(event.get("event_id") or uuid.uuid4())
                event["event_id"] = event_id
                self.db.execute(
                    """INSERT INTO events(trip_id, event_id, payload) VALUES (?, ?, ?)
                       ON CONFLICT(trip_id, event_id) DO UPDATE SET payload = excluded.payload""",
                    (trip_id, event_id, json.dumps(event)),
                )
                lines.append(json.dumps(event))
            self.db.commit()
        (trip_dir / "events.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
        return 200, {"trip_id": trip_id, "count": len(events)}

    def begin_upload(self, device_id: str, body: dict) -> tuple[int, dict]:
        object_id = str(body.get("object_id") or "")
        kind = str(body.get("object_kind") or "")
        digest = str(body.get("sha256") or "").lower()
        size = int(body.get("byte_size") or 0)
        trip_id = body.get("trip_id")
        reupload = bool(body.get("reupload"))
        if kind not in {"clip", "track_chunk", "trip_manifest", "event_batch"} or size <= 0 or len(digest) != 64:
            return 400, {"error": "invalid_upload"}
        try:
            uuid.UUID(object_id)
        except Exception:
            return 400, {"error": "invalid_object_id"}
        with self.lock:
            existing = self.db.execute("SELECT * FROM objects WHERE object_id = ?", (object_id,)).fetchone()
            if existing and existing["tombstone"] and not reupload:
                return 410, {"error": "object_tombstoned"}
            if existing and existing["sha256"] == digest and existing["stored_path"] and not existing["tombstone"]:
                receipt = self._receipt_for(object_id, digest)
                return 200, {"stored": True, "receipt": receipt}
            upload = self.db.execute(
                "SELECT * FROM uploads WHERE object_id = ? AND sha256 = ? AND device_id = ?",
                (object_id, digest, device_id),
            ).fetchone()
            if upload:
                return 200, {
                    "upload_id": upload["upload_id"],
                    "offset": upload["offset"],
                    "byte_size": upload["byte_size"],
                }
            upload_id = str(uuid.uuid4())
            part = self.cfg.storage_root / "tmp" / f"{upload_id}.part"
            part.write_bytes(b"")
            self.db.execute(
                """INSERT INTO uploads(upload_id, device_id, object_id, trip_id, object_kind, sha256, byte_size, offset, part_path)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)""",
                (upload_id, device_id, object_id, trip_id, kind, digest, size, str(part)),
            )
            self.db.commit()
        return 201, {"upload_id": upload_id, "offset": 0, "byte_size": size}

    def upload_offset(self, device_id: str, upload_id: str) -> tuple[int, dict, dict]:
        row = self._upload(device_id, upload_id)
        if not row:
            return 404, {"error": "unknown_upload"}, {}
        headers = {"Upload-Offset": str(row["offset"]), "Upload-Length": str(row["byte_size"])}
        return 200, {}, headers

    def append_upload(self, device_id: str, upload_id: str, offset: int, chunk: bytes) -> tuple[int, dict, dict]:
        with self.lock:
            row = self._upload(device_id, upload_id)
            if not row:
                return 404, {"error": "unknown_upload"}, {}
            if offset != row["offset"]:
                return 409, {"error": "offset_mismatch", "offset": row["offset"]}, {"Upload-Offset": str(row["offset"])}
            if row["offset"] + len(chunk) > row["byte_size"]:
                return 400, {"error": "overflow"}, {}
            with open(row["part_path"], "ab") as fh:
                fh.write(chunk)
            new_off = row["offset"] + len(chunk)
            self.db.execute("UPDATE uploads SET offset = ? WHERE upload_id = ?", (new_off, upload_id))
            self.db.commit()
        return 204, {}, {"Upload-Offset": str(new_off)}

    def complete_upload(self, device_id: str, upload_id: str) -> tuple[int, dict]:
        with self.lock:
            row = self._upload(device_id, upload_id)
            if not row:
                existing = self.db.execute("SELECT object_id, sha256 FROM uploads WHERE upload_id = ?", (upload_id,)).fetchone()
                if existing:
                    receipt = self._receipt_for(existing["object_id"], existing["sha256"])
                    if receipt:
                        return 200, receipt
                return 404, {"error": "unknown_upload"}
            part = Path(row["part_path"])
            if not part.is_file() or part.stat().st_size != row["byte_size"]:
                return 400, {"error": "incomplete"}
            digest = sha256_file(part)
            if digest != row["sha256"]:
                part.unlink(missing_ok=True)
                self.db.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
                self.db.commit()
                return 422, {"error": "hash_mismatch"}
            ciphertext = part.read_bytes()
            stored = self._object_path(device_id, row["trip_id"], row["object_kind"], row["object_id"])
            stored.parent.mkdir(parents=True, exist_ok=True)
            stored.write_bytes(seal_at_rest(self.storage_key, ciphertext))
            os.chmod(stored, 0o600)
            received = iso()
            locked = 1 if row["object_kind"] == "clip" and self._clip_locked(row["trip_id"], row["object_id"]) else 0
            self.db.execute(
                """INSERT INTO objects(object_id, trip_id, device_id, object_kind, sha256, byte_size, stored_path, locked, retention_class, received_at, tombstone)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                   ON CONFLICT(object_id) DO UPDATE SET
                     sha256 = excluded.sha256,
                     byte_size = excluded.byte_size,
                     stored_path = excluded.stored_path,
                     received_at = excluded.received_at,
                     tombstone = 0,
                     locked = excluded.locked,
                     retention_class = excluded.retention_class""",
                (
                    row["object_id"],
                    row["trip_id"],
                    device_id,
                    row["object_kind"],
                    digest,
                    row["byte_size"],
                    str(stored.relative_to(self.cfg.storage_root)),
                    locked,
                    "locked" if locked else "normal",
                    received,
                ),
            )
            receipt = self._store_receipt(row["object_kind"], row["object_id"], digest, received)
            self.db.execute("DELETE FROM uploads WHERE upload_id = ?", (upload_id,))
            self.db.commit()
        part.unlink(missing_ok=True)
        self._write_object_meta(device_id, row, digest, received)
        if self.cfg.replication != "off":
            try:
                replicate_object(self.cfg, row["object_id"], digest, ciphertext)
                with self.lock:
                    self.db.execute(
                        "INSERT OR REPLACE INTO cloud_receipts(object_id, sha256, stored_at) VALUES (?, ?, ?)",
                        (row["object_id"], digest, iso()),
                    )
                    self.db.commit()
            except Exception as exc:
                receipt["cloud_error"] = str(exc)
        receipt["cloud_confirmed"] = self._cloud_confirmed(row["object_id"], digest)
        return 200, receipt

    def list_trips(self, device_id: str) -> tuple[int, dict]:
        rows = self.db.execute(
            "SELECT payload FROM trips WHERE device_id = ? ORDER BY started_at DESC",
            (device_id,),
        ).fetchall()
        trips = [json.loads(r["payload"]) for r in rows]
        return 200, {"trips": trips}

    def trip_detail(self, device_id: str, trip_id: str) -> tuple[int, dict]:
        row = self.db.execute(
            "SELECT payload FROM trips WHERE trip_id = ? AND device_id = ?",
            (trip_id, device_id),
        ).fetchone()
        if not row:
            return 404, {"error": "unknown_trip"}
        objects = self.db.execute(
            "SELECT object_id, object_kind, sha256, byte_size, locked, tombstone FROM objects WHERE trip_id = ?",
            (trip_id,),
        ).fetchall()
        receipts = []
        for obj in objects:
            rec = self._receipt_for(obj["object_id"], obj["sha256"])
            if rec:
                receipts.append(rec)
        return 200, {
            "trip": json.loads(row["payload"]),
            "objects": [dict(o) for o in objects],
            "receipts": receipts,
            "cloud_receipts": [
                dict(r)
                for r in self.db.execute(
                    "SELECT object_id, sha256, stored_at FROM cloud_receipts WHERE object_id IN (SELECT object_id FROM objects WHERE trip_id = ?)",
                    (trip_id,),
                ).fetchall()
            ],
            "confirmed": self._trip_confirmed(device_id, trip_id),
        }

    def revoke(self, device_id: str) -> None:
        with self.lock:
            self.db.execute("UPDATE devices SET revoked = 1 WHERE device_id = ?", (device_id,))
            self.db.execute("DELETE FROM tokens WHERE device_id = ?", (device_id,))
            self.db.commit()

    def apply_retention(self) -> dict:
        now = utcnow()
        removed = 0
        rows = self.db.execute(
            "SELECT * FROM objects WHERE tombstone = 0 AND stored_path IS NOT NULL"
        ).fetchall()
        usage = 0
        live = []
        for row in rows:
            path = self.cfg.storage_root / row["stored_path"]
            size = path.stat().st_size if path.is_file() else 0
            usage += size
            live.append((row, path, size))
        for row, path, size in live:
            received = datetime.fromisoformat(row["received_at"].replace("Z", "+00:00"))
            age = now - received
            limit = self.cfg.locked_retention_days if row["retention_class"] == "locked" else self.cfg.normal_retention_days
            if age > timedelta(days=limit) and not (row["retention_class"] == "locked" and age <= timedelta(days=self.cfg.locked_retention_days)):
                self._tombstone(row, path)
                removed += 1
                usage -= size
        if self.cfg.quota_bytes and usage > self.cfg.quota_bytes:
            unlocked = sorted(
                [item for item in live if item[0]["retention_class"] != "locked" and not item[0]["tombstone"]],
                key=lambda item: item[0]["received_at"] or "",
            )
            for row, path, size in unlocked:
                if usage <= self.cfg.quota_bytes:
                    break
                current = self.db.execute("SELECT tombstone FROM objects WHERE object_id = ?", (row["object_id"],)).fetchone()
                if current and current["tombstone"]:
                    continue
                self._tombstone(row, path)
                removed += 1
                usage -= size
        return {"removed": removed, "usage": usage}

    def ciphertext(self, object_id: str) -> bytes | None:
        row = self.db.execute("SELECT stored_path FROM objects WHERE object_id = ? AND tombstone = 0", (object_id,)).fetchone()
        if not row or not row["stored_path"]:
            return None
        blob = (self.cfg.storage_root / row["stored_path"]).read_bytes()
        return open_at_rest(self.storage_key, blob)

    def fetch_object(self, device_id: str, object_id: str) -> tuple[int, dict | bytes, dict]:
        """Return the client-sealed object so a paired phone can decrypt a destination copy."""
        try:
            uuid.UUID(object_id)
        except Exception:
            return 400, {"error": "invalid_object_id"}, {}
        row = self.db.execute(
            "SELECT * FROM objects WHERE object_id = ? AND device_id = ?",
            (object_id, device_id),
        ).fetchone()
        if not row:
            return 404, {"error": "unknown_object"}, {}
        if row["tombstone"] or not row["stored_path"]:
            return 410, {"error": "object_tombstoned"}, {}
        blob = self.ciphertext(object_id)
        if blob is None:
            return 404, {"error": "unknown_object"}, {}
        headers = {
            "Content-Type": "application/octet-stream",
            "X-Skycar-SHA256": row["sha256"],
            "X-Skycar-Object-Kind": row["object_kind"],
        }
        return 200, blob, headers

    def _device(self, device_id: str):
        return self.db.execute(
            "SELECT * FROM devices WHERE device_id = ? AND revoked = 0",
            (device_id,),
        ).fetchone()

    def _upload(self, device_id: str, upload_id: str):
        return self.db.execute(
            "SELECT * FROM uploads WHERE upload_id = ? AND device_id = ?",
            (upload_id, device_id),
        ).fetchone()

    def _trip_dir(self, device_id: str, trip_id: str | None) -> Path:
        trip = trip_id or "unassigned"
        path = self.cfg.storage_root / "devices" / device_id / "trips" / trip
        path.mkdir(parents=True, exist_ok=True)
        (path / "clips").mkdir(exist_ok=True)
        (path / "tracks").mkdir(exist_ok=True)
        return path

    def _object_path(self, device_id: str, trip_id: str | None, kind: str, object_id: str) -> Path:
        trip_dir = self._trip_dir(device_id, trip_id)
        if kind == "clip":
            return trip_dir / "clips" / f"{object_id}.sealed"
        if kind == "track_chunk":
            return trip_dir / "tracks" / f"{object_id}.sealed"
        return trip_dir / f"{object_id}.{kind}.sealed"

    def _write_trip_json(self, device_id: str, trip_id: str, body: dict) -> None:
        (self._trip_dir(device_id, trip_id) / "trip.json").write_text(json.dumps(body, indent=2), encoding="utf-8")

    def _write_object_meta(self, device_id: str, row, digest: str, received: str) -> None:
        trip_dir = self._trip_dir(device_id, row["trip_id"])
        meta = {
            "object_id": row["object_id"],
            "object_kind": row["object_kind"],
            "sha256": digest,
            "byte_size": row["byte_size"],
            "received_at": received,
        }
        if row["object_kind"] == "clip":
            meta.update(self._clip_fields(device_id, row["trip_id"], row["object_id"]))
            (trip_dir / "clips" / f"{row['object_id']}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        elif row["object_kind"] == "track_chunk":
            (trip_dir / "tracks" / f"{row['object_id']}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    def _trip_payload(self, device_id: str, trip_id: str | None) -> dict:
        if not trip_id:
            return {}
        row = self.db.execute(
            "SELECT payload FROM trips WHERE trip_id = ? AND device_id = ?",
            (trip_id, device_id),
        ).fetchone()
        if not row:
            return {}
        try:
            payload = json.loads(row["payload"])
        except json.JSONDecodeError:
            return {}
        return payload if isinstance(payload, dict) else {}

    def _clip_fields(self, device_id: str, trip_id: str | None, object_id: str) -> dict:
        fields: dict = {}
        payload = self._trip_payload(device_id, trip_id)
        for clip in payload.get("clips") or []:
            if not isinstance(clip, dict):
                continue
            clip_id = str(clip.get("clip_id") or clip.get("clipId") or clip.get("id") or "")
            if clip_id.lower() != str(object_id).lower():
                continue
            for src, dest in (
                ("clip_id", "clip_id"),
                ("clipId", "clip_id"),
                ("trip_id", "trip_id"),
                ("tripId", "trip_id"),
                ("index", "index"),
                ("started_at", "started_at"),
                ("startedAt", "started_at"),
                ("ended_at", "ended_at"),
                ("endedAt", "ended_at"),
                ("duration_ms", "duration_ms"),
                ("durationMs", "duration_ms"),
                ("codec", "codec"),
                ("width", "width"),
                ("height", "height"),
                ("fps", "fps"),
                ("has_audio", "has_audio"),
                ("hasAudio", "has_audio"),
                ("locked", "locked"),
                ("lock_reason", "lock_reason"),
                ("lockReason", "lock_reason"),
            ):
                if src in clip and clip[src] is not None and dest not in fields:
                    fields[dest] = clip[src]
            break
        if "clip_id" not in fields:
            fields["clip_id"] = object_id
        if trip_id and "trip_id" not in fields:
            fields["trip_id"] = trip_id
        if "locked" not in fields:
            fields["locked"] = self._clip_locked(trip_id, object_id)
        return fields

    def _refresh_clip_sidecars(self, device_id: str, trip_id: str) -> None:
        rows = self.db.execute(
            "SELECT * FROM objects WHERE trip_id = ? AND device_id = ? AND object_kind = 'clip' AND tombstone = 0",
            (trip_id, device_id),
        ).fetchall()
        for row in rows:
            self._write_object_meta(device_id, row, row["sha256"], row["received_at"])

    def _store_receipt(self, kind: str, object_id: str, digest: str, stored_at: str) -> dict:
        existing = self._receipt_for(object_id, digest)
        if existing:
            return existing
        receipt = {
            "receipt_id": str(uuid.uuid4()),
            "destination_id": self.cfg.destination_id,
            "object_kind": kind,
            "object_id": object_id,
            "sha256": digest,
            "stored_at": stored_at,
        }
        self.db.execute(
            """INSERT INTO receipts(receipt_id, destination_id, object_kind, object_id, sha256, stored_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                receipt["receipt_id"],
                receipt["destination_id"],
                kind,
                object_id,
                digest,
                stored_at,
            ),
        )
        return receipt

    def _receipt_for(self, object_id: str, digest: str) -> dict | None:
        row = self.db.execute(
            "SELECT * FROM receipts WHERE object_id = ? AND sha256 = ? AND destination_id = ?",
            (object_id, digest, self.cfg.destination_id),
        ).fetchone()
        return dict(row) if row else None

    def _cloud_confirmed(self, object_id: str, digest: str) -> bool:
        if self.cfg.replication == "off":
            return False
        row = self.db.execute(
            "SELECT 1 FROM cloud_receipts WHERE object_id = ? AND sha256 = ?",
            (object_id, digest),
        ).fetchone()
        return bool(row)

    def _trip_confirmed(self, device_id: str, trip_id: str) -> bool:
        man = self.db.execute("SELECT payload FROM manifests WHERE trip_id = ?", (trip_id,)).fetchone()
        if not man:
            return False
        payload = json.loads(man["payload"])
        needed = []
        for item in payload.get("clips", []) + payload.get("track_chunks", []) + payload.get("events", []):
            needed.append((item["id"], item["sha256"]))
        if payload.get("manifest"):
            needed.append((payload["manifest"]["id"], payload["manifest"]["sha256"]))
        for object_id, digest in needed:
            if not self._receipt_for(object_id, digest):
                return False
            if self.cfg.replication != "off" and not self._cloud_confirmed(object_id, digest):
                return False
        return True

    def _clip_locked(self, trip_id: str | None, object_id: str) -> bool:
        if not trip_id:
            return False
        man = self.db.execute("SELECT payload FROM manifests WHERE trip_id = ?", (trip_id,)).fetchone()
        if not man:
            return False
        payload = json.loads(man["payload"])
        for clip in payload.get("clips", []):
            if clip.get("id") == object_id and clip.get("locked"):
                return True
        return False

    def _tombstone(self, row, path: Path) -> None:
        path.unlink(missing_ok=True)
        with self.lock:
            self.db.execute(
                "UPDATE objects SET tombstone = 1, stored_path = NULL WHERE object_id = ?",
                (row["object_id"],),
            )
            self.db.commit()


def _decode_sig(value: str) -> bytes:
    import base64

    text = value.strip()
    pad = "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text + pad)
    except Exception:
        return base64.urlsafe_b64decode(text + pad)
