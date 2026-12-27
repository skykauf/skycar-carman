"""Linux checks that the phone trip layout matches home ingest and analysis ingest.

These checks do not compile the iOS app and do not talk to a phone.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "server"))

from skycar.config import Config
from skycar.core import Ingest
from skycar.crypto import generate_storage_key, sha256_hex, write_secret_file
from skycar_analysis.crypto import seal_object
from skycar_analysis.home import analyze_ready, init_local, load_home_config, trip_ready
from skycar_analysis.ingest import discover_trips, load_trip


TRIP_ID = "AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA"
DEVICE_ID = "BBBBBBBB-BBBB-4BBB-8BBB-BBBBBBBBBBBB"
CLIP_ID = "CCCCCCCC-CCCC-4CCC-8CCC-CCCCCCCCCCCC"
CHUNK_ID = "DDDDDDDD-DDDD-4DDD-8DDD-DDDDDDDDDDDD"
EVENT_BATCH_ID = "EEEEEEEE-EEEE-4EEE-8EEE-EEEEEEEEEEEE"
MANIFEST_ID = "FFFFFFFF-FFFF-4FFF-8FFF-FFFFFFFFFFFF"
ARCHIVE_KEY = bytes(range(32))


def iso(stamp: datetime) -> str:
    return stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def write_phone_trip(root: Path) -> Path:
    """Write the camelCase layout the iPhone app stores under Application Support/Skycar."""
    trip_dir = root / "trips" / TRIP_ID
    (trip_dir / "clips").mkdir(parents=True)
    (trip_dir / "tracks").mkdir(parents=True)
    (trip_dir / "events").mkdir(parents=True)
    start = datetime(2026, 6, 1, 16, 0, tzinfo=timezone.utc)
    points = []
    for index in range(12):
        at = start + timedelta(seconds=index * 2)
        points.append(
            {
                "at": iso(at),
                "lat": 37.2 + index * 0.0002,
                "lon": -122.1 + index * 0.0003,
                "speedMps": 12.0,
                "courseDeg": 80.0,
                "hAccuracyM": 4.5,
                "altitudeM": 18.0,
            }
        )
    clip_plain = b"skycar-phone-clip-bytes"
    sealed_clip = seal_object(clip_plain, archive_key=ARCHIVE_KEY, object_id=uuid.UUID(CLIP_ID))
    sealed_chunk = seal_object(json.dumps(points).encode("utf-8"), archive_key=ARCHIVE_KEY, object_id=uuid.UUID(CHUNK_ID))
    events = [
        {
            "eventId": "11111111-1111-4111-8111-111111111111",
            "tripId": TRIP_ID,
            "clipId": CLIP_ID,
            "at": iso(start),
            "kind": "trip_start",
            "detail": "manual",
        },
        {
            "eventId": "22222222-2222-4222-8222-222222222222",
            "tripId": TRIP_ID,
            "clipId": CLIP_ID,
            "at": iso(start + timedelta(seconds=8)),
            "kind": "camera_gap_start",
            "detail": "background_or_lock",
        },
        {
            "eventId": "33333333-3333-4333-8333-333333333333",
            "tripId": TRIP_ID,
            "clipId": CLIP_ID,
            "at": iso(start + timedelta(seconds=10)),
            "kind": "incident_lock",
            "detail": "manual",
        },
        {
            "eventId": "44444444-4444-4444-8444-444444444444",
            "tripId": TRIP_ID,
            "at": iso(start + timedelta(seconds=22)),
            "kind": "trip_end",
            "detail": "manual",
        },
    ]
    sealed_events = seal_object(json.dumps(events).encode("utf-8"), archive_key=ARCHIVE_KEY, object_id=uuid.UUID(EVENT_BATCH_ID))
    clip = {
        "clipId": CLIP_ID,
        "tripId": TRIP_ID,
        "index": 0,
        "startedAt": iso(start),
        "endedAt": iso(start + timedelta(seconds=8)),
        "durationMs": 8000,
        "codec": "hevc",
        "width": 1920,
        "height": 1080,
        "fps": 30,
        "byteSize": len(sealed_clip),
        "sha256": sha256_hex(sealed_clip),
        "wrappedContentKey": "d3JhcHBlZA==",
        "hasAudio": False,
        "locked": True,
        "lockReason": "manual",
        "localPath": f"/app/clips/{CLIP_ID}.sealed",
        "uploadState": "queued",
        "receipts": [],
    }
    trip = {
        "tripId": TRIP_ID,
        "deviceId": DEVICE_ID,
        "startedAt": iso(start),
        "endedAt": iso(start + timedelta(seconds=22)),
        "startReason": "manual",
        "endReason": "manual",
        "distanceM": 420.5,
        "clipCount": 1,
        "videoGapCount": 1,
        "uploadState": "queued",
        "locked": True,
        "requiredDestinations": ["home"],
        "clips": [clip],
        "chunks": [
            {
                "chunkId": CHUNK_ID,
                "tripId": TRIP_ID,
                "seq": 0,
                "startedAt": iso(start),
                "endedAt": iso(start + timedelta(seconds=22)),
                "pointCount": len(points),
                "sha256": sha256_hex(sealed_chunk),
                "byteSize": len(sealed_chunk),
                "localPath": f"/app/tracks/{CHUNK_ID}.sealed",
                "uploadState": "queued",
                "receipts": [],
            }
        ],
        "events": events,
        "receipts": [],
        "eventBatch": {
            "objectId": EVENT_BATCH_ID,
            "sha256": sha256_hex(sealed_events),
            "byteSize": len(sealed_events),
            "localPath": f"/app/events/{EVENT_BATCH_ID}.sealed",
            "uploadState": "queued",
            "receipts": [],
        },
    }
    manifest_body = {
        "trip_id": TRIP_ID.lower(),
        "clips": [{"id": CLIP_ID.lower(), "sha256": clip["sha256"], "locked": True}],
        "track_chunks": [{"id": CHUNK_ID.lower(), "sha256": sha256_hex(sealed_chunk)}],
        "events": [{"id": EVENT_BATCH_ID.lower(), "sha256": sha256_hex(sealed_events)}],
    }
    sealed_manifest = seal_object(json.dumps(manifest_body).encode("utf-8"), archive_key=ARCHIVE_KEY, object_id=uuid.UUID(MANIFEST_ID))
    trip["manifest"] = {
        "objectId": MANIFEST_ID,
        "sha256": sha256_hex(sealed_manifest),
        "byteSize": len(sealed_manifest),
        "localPath": f"/app/{MANIFEST_ID}.manifest.sealed",
        "uploadState": "queued",
        "receipts": [],
    }
    (trip_dir / "trip.json").write_text(json.dumps(trip, indent=2) + "\n", encoding="utf-8")
    (trip_dir / "events.jsonl").write_text("".join(json.dumps(event, indent=2) + "\n" for event in events), encoding="utf-8")
    (trip_dir / "clips" / f"{CLIP_ID}.json").write_text(json.dumps(clip, indent=2) + "\n", encoding="utf-8")
    (trip_dir / "clips" / f"{CLIP_ID}.sealed").write_bytes(sealed_clip)
    (trip_dir / "tracks" / f"{CHUNK_ID}.sealed").write_bytes(sealed_chunk)
    (trip_dir / "events" / f"{EVENT_BATCH_ID}.sealed").write_bytes(sealed_events)
    (trip_dir / f"{MANIFEST_ID}.manifest.sealed").write_bytes(sealed_manifest)
    return trip_dir


def phone_upload_payload(trip_dir: Path) -> dict:
    trip = json.loads((trip_dir / "trip.json").read_text(encoding="utf-8"))
    clip = trip["clips"][0]
    return {
        "trip": {
            "trip_id": trip["tripId"].lower(),
            "device_id": trip["deviceId"].lower(),
            "started_at": trip["startedAt"],
            "ended_at": trip["endedAt"],
            "start_reason": trip["startReason"],
            "end_reason": trip["endReason"],
            "distance_m": trip["distanceM"],
            "clip_count": trip["clipCount"],
            "video_gap_count": trip["videoGapCount"],
            "upload_state": trip["uploadState"],
            "locked": trip["locked"],
            "required_destinations": trip["requiredDestinations"],
            "clips": [
                {
                    "clip_id": clip["clipId"].lower(),
                    "trip_id": clip["tripId"].lower(),
                    "index": clip["index"],
                    "started_at": clip["startedAt"],
                    "ended_at": clip["endedAt"],
                    "duration_ms": clip["durationMs"],
                    "codec": clip["codec"],
                    "width": clip["width"],
                    "height": clip["height"],
                    "fps": clip["fps"],
                    "byte_size": clip["byteSize"],
                    "sha256": clip["sha256"],
                    "has_audio": clip["hasAudio"],
                    "locked": clip["locked"],
                    "lock_reason": clip["lockReason"],
                    "upload_state": clip["uploadState"],
                }
            ],
            "events": [
                {
                    "event_id": event["eventId"].lower(),
                    "trip_id": event["tripId"].lower(),
                    "clip_id": event.get("clipId", "").lower() or None,
                    "kind": event["kind"],
                    "detail": event["detail"],
                    "at": event["at"],
                }
                for event in trip["events"]
            ],
        },
        "events": [
            {
                "event_id": event["eventId"].lower(),
                "trip_id": event["tripId"].lower(),
                **({"clip_id": event["clipId"].lower()} if event.get("clipId") else {}),
                "kind": event["kind"],
                "detail": event["detail"],
                "at": event["at"],
            }
            for event in trip["events"]
        ],
        "manifest": {
            "clips": [{"id": CLIP_ID.lower(), "sha256": clip["sha256"], "locked": True}],
            "track_chunks": [{"id": CHUNK_ID.lower(), "sha256": trip["chunks"][0]["sha256"]}],
            "events": [{"id": EVENT_BATCH_ID.lower(), "sha256": trip["eventBatch"]["sha256"]}],
            "manifest": {"id": MANIFEST_ID.lower(), "sha256": trip["manifest"]["sha256"]},
        },
        "objects": [
            ("clip", CLIP_ID.lower(), trip_dir / "clips" / f"{CLIP_ID}.sealed"),
            ("track_chunk", CHUNK_ID.lower(), trip_dir / "tracks" / f"{CHUNK_ID}.sealed"),
            ("event_batch", EVENT_BATCH_ID.lower(), trip_dir / "events" / f"{EVENT_BATCH_ID}.sealed"),
            ("trip_manifest", MANIFEST_ID.lower(), trip_dir / f"{MANIFEST_ID}.manifest.sealed"),
        ],
    }


def store_object(ingest: Ingest, device_id: str, trip_id: str, kind: str, object_id: str, path: Path) -> dict:
    blob = path.read_bytes()
    digest = sha256_hex(blob)
    status, payload = ingest.begin_upload(
        device_id,
        {
            "object_kind": kind,
            "object_id": object_id,
            "trip_id": trip_id,
            "sha256": digest,
            "byte_size": len(blob),
        },
    )
    if status == 200 and payload.get("stored"):
        return payload["receipt"]
    if status != 201:
        raise AssertionError(payload)
    upload_id = payload["upload_id"]
    status, _, _ = ingest.append_upload(device_id, upload_id, 0, blob)
    if status != 204:
        raise AssertionError(status)
    status, receipt = ingest.complete_upload(device_id, upload_id)
    if status != 200:
        raise AssertionError(receipt)
    return receipt


class PipelineLayoutTests(unittest.TestCase):
    def test_phone_layout_loads_in_analysis(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trip_dir = write_phone_trip(root)
            found = discover_trips(root)
            self.assertEqual(found, [trip_dir.resolve()])
            bundle = load_trip(trip_dir, archive_key=ARCHIVE_KEY)
            self.assertEqual(bundle.layout, "phone")
            self.assertEqual(len(bundle.points), 12)
            self.assertEqual(bundle.points[0].speed_mps, 12.0)
            self.assertEqual(len(bundle.clips), 1)
            self.assertEqual(bundle.clips[0].duration_ms, 8000)
            self.assertTrue(bundle.clips[0].locked)
            self.assertEqual(bundle.clips[0].lock_reason, "manual")
            self.assertIsNotNone(bundle.clips[0].media_path)
            kinds = {event.kind for event in bundle.events}
            self.assertIn("camera_gap_start", kinds)
            self.assertTrue(any(event.clip_id for event in bundle.events))
            self.assertEqual(bundle.trip.get("video_gap_count"), 1)
            self.assertEqual(bundle.trip.get("end_reason"), "manual")

    def test_server_ingest_matches_analysis_watcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            phone = write_phone_trip(root / "phone")
            payload = phone_upload_payload(phone)
            server_root = root / "server"
            server_root.mkdir()
            storage_key = server_root / "storage.key"
            # Server key files are 32 raw bytes. Include edge bytes that a
            # text strip would drop, so the watcher must read the file as written.
            write_secret_file(storage_key, b"\n" + generate_storage_key()[1:31] + b" ")
            cfg = Config(
                storage_root=server_root / "data",
                storage_key=storage_key,
                tls_cert=server_root / "tls.crt",
                tls_key=server_root / "tls.key",
                replication="off",
                local_dir=server_root,
            )
            ingest = Ingest(cfg)
            device_id = DEVICE_ID.lower()
            trip_id = TRIP_ID.lower()
            status, _ = ingest.upsert_trip(device_id, trip_id, payload["trip"])
            self.assertEqual(status, 200)
            status, _ = ingest.put_events(device_id, trip_id, {"events": payload["events"]})
            self.assertEqual(status, 200)
            status, _ = ingest.put_manifest(device_id, trip_id, payload["manifest"])
            self.assertEqual(status, 200)
            receipts = []
            for kind, object_id, path in payload["objects"]:
                receipts.append(store_object(ingest, device_id, trip_id, kind, object_id, path))
            self.assertEqual(len(receipts), 4)
            for receipt, (_kind, object_id, path) in zip(receipts, payload["objects"]):
                self.assertEqual(receipt["sha256"], sha256_hex(path.read_bytes()))
                self.assertEqual(receipt["object_id"], object_id)
                self.assertEqual(receipt["destination_id"], "home")

            landed = cfg.storage_root / "devices" / device_id / "trips" / trip_id
            trip_json = json.loads((landed / "trip.json").read_text(encoding="utf-8"))
            self.assertEqual(trip_json["video_gap_count"], 1)
            self.assertEqual(trip_json["end_reason"], "manual")
            self.assertEqual(trip_json["clips"][0]["duration_ms"], 8000)
            sidecar = json.loads((landed / "clips" / f"{CLIP_ID.lower()}.json").read_text(encoding="utf-8"))
            self.assertEqual(sidecar["duration_ms"], 8000)
            self.assertTrue(sidecar["locked"])
            self.assertEqual(sidecar["lock_reason"], "manual")
            events_text = (landed / "events.jsonl").read_text(encoding="utf-8")
            self.assertIn("clip_id", events_text)
            ready, reason = trip_ready(landed)
            self.assertTrue(ready, reason)

            status, blob, headers = ingest.fetch_object(device_id, CLIP_ID.lower())
            self.assertEqual(status, 200)
            self.assertEqual(headers["X-Skycar-SHA256"], sha256_hex(blob))
            self.assertEqual(blob, (phone / "clips" / f"{CLIP_ID}.sealed").read_bytes())

            local = root / "analysis-local"
            init_local(local)
            (local / "archive.key").write_bytes(ARCHIVE_KEY)
            config = local / "config.toml"
            config.write_text(
                "\n".join(
                    [
                        f'storage_root = "{cfg.storage_root}"',
                        f'output_dir = "{local / "out"}"',
                        f'archive_key = "{local / "archive.key"}"',
                        f'storage_key = "{storage_key}"',
                        'device = "cpu"',
                        "frames = 0",
                        "poll_seconds = 1",
                        'review_host = "127.0.0.1"',
                        "review_port = 8765",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            results = analyze_ready(load_home_config(config))
            self.assertEqual(results[0]["status"], "analyzed", results)
            bundle = load_trip(landed, archive_key=ARCHIVE_KEY, storage_key=storage_key.read_bytes())
            self.assertEqual(bundle.layout, "home_server")
            self.assertEqual(len(bundle.points), 12)
            self.assertEqual(bundle.clips[0].duration_ms, 8000)
            self.assertTrue(bundle.clips[0].locked)
            self.assertTrue(any(event.clip_id for event in bundle.events))
            self.assertEqual(bundle.trip.get("video_gap_count"), 1)


if __name__ == "__main__":
    unittest.main()
