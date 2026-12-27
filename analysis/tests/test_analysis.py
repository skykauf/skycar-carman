import json
import tempfile
import unittest
from pathlib import Path

from skycar_analysis.analyze import analyze_trip
from skycar_analysis.crypto import load_key_file, open_object, seal_at_rest, seal_object
from skycar_analysis.device import select_device
from skycar_analysis.ingest import discover_trips, load_trip
from skycar_analysis.report import write_index, write_trip
from skycar_analysis.synth import TRIP_ID, write_synthetic_trip

import uuid


class AnalysisTests(unittest.TestCase):
    def test_seal_roundtrip(self):
        key = bytes(range(32))
        object_id = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
        blob = seal_object(b"road-bytes", archive_key=key, object_id=object_id)
        self.assertTrue(blob.startswith(b"SKY1"))
        plain = open_object(blob, key)
        self.assertEqual(plain, b"road-bytes")
        wrapped = seal_at_rest(bytes([3]) * 32, blob)
        self.assertTrue(wrapped.startswith(b"SKYS"))
        with self.assertRaises(Exception):
            open_object(blob, bytes(reversed(range(32))))

    def test_plaintext_trip_metrics_and_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_synthetic_trip(root)
            trips = discover_trips(root)
            self.assertEqual(len(trips), 1)
            bundle = load_trip(trips[0])
            self.assertGreater(len(bundle.points), 100)
            self.assertEqual(bundle.trip_id, TRIP_ID)
            out = root / "out"
            result = analyze_trip(bundle, out, device_prefer="cpu", frame_count=3)
            metrics = result["metrics"]
            self.assertGreater(metrics["distance_m"], 500)
            self.assertGreater(metrics["max_speed_mps"], 12)
            self.assertLess(metrics["max_decel_mps2"], -2.5)
            kinds = {event["kind"] for event in result["events"]}
            self.assertIn("hard_brake", kinds)
            self.assertIn("stop", kinds)
            self.assertIn("incident_lock", kinds)
            self.assertIn("camera_gap_start", kinds)
            self.assertTrue(result["summary"]["sequence"]["window_count"] > 0)
            write_trip(out, result)
            write_index(out, [result["summary"]])
            report = (out / "trips" / TRIP_ID / "report.html").read_text(encoding="utf-8")
            self.assertIn("hard_brake", report)
            self.assertTrue((out / "index.html").is_file())

    def test_sealed_trip_needs_local_key(self):
        key = bytes([7]) * 32
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_synthetic_trip(root, sealed=True, archive_key=key)
            trip_dir = discover_trips(root)[0]
            closed = load_trip(trip_dir)
            self.assertEqual(closed.points, [])
            self.assertTrue(any("archive key" in warning for warning in closed.warnings))
            (root / "open").mkdir()
            opened = load_trip(trip_dir, archive_key=key, work_dir=root / "open")
            self.assertGreater(len(opened.points), 100)
            self.assertTrue(opened.clips[0].media_path)
            result = analyze_trip(opened, root / "out", device_prefer="cpu", frame_count=2)
            self.assertGreater(result["metrics"]["distance_m"], 500)

    def test_phone_camel_case_and_server_wrap(self):
        key = bytes([9]) * 32
        storage = bytes([4]) * 32
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trip = root / "devices" / "dev" / "trips" / TRIP_ID
            (trip / "tracks").mkdir(parents=True)
            (trip / "clips").mkdir()
            (trip / "trip.json").write_text(
                json.dumps(
                    {
                        "tripId": TRIP_ID,
                        "startedAt": "2026-06-01T16:00:00Z",
                        "endedAt": "2026-06-01T16:00:04Z",
                        "clips": [
                            {
                                "clipId": "33333333-3333-4333-8333-333333333333",
                                "index": 0,
                                "startedAt": "2026-06-01T16:00:00Z",
                                "durationMs": 4000,
                                "locked": False,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (trip / "events.jsonl").write_text(
                '{\n  "eventId" : "e1",\n  "tripId" : "%s",\n  "at" : "2026-06-01T16:00:00Z",\n  "kind" : "trip_start",\n  "detail" : "manual"\n}\n'
                % TRIP_ID,
                encoding="utf-8",
            )
            points = [
                {
                    "at": "2026-06-01T16:00:00Z",
                    "lat": 12.34,
                    "lon": 45.67,
                    "speedMps": 0.0,
                    "courseDeg": 90.0,
                    "hAccuracyM": 5.0,
                    "altitudeM": 12.0,
                },
                {
                    "at": "2026-06-01T16:00:02Z",
                    "lat": 12.34,
                    "lon": 45.6702,
                    "speedMps": 8.0,
                    "courseDeg": 90.0,
                    "hAccuracyM": 5.0,
                    "altitudeM": 12.0,
                },
            ]
            chunk_id = uuid.UUID("44444444-4444-4444-8444-444444444444")
            sealed = seal_object(json.dumps(points).encode(), archive_key=key, object_id=chunk_id)
            (trip / "tracks" / f"{chunk_id}.sealed").write_bytes(seal_at_rest(storage, sealed))
            (trip / "tracks" / f"{chunk_id}.json").write_text(
                json.dumps({"object_id": str(chunk_id), "sha256": "00", "byte_size": 12}),
                encoding="utf-8",
            )
            (root / "open").mkdir()
            bundle = load_trip(trip, archive_key=key, storage_key=storage, work_dir=root / "open")
            self.assertEqual(len(bundle.points), 2)
            self.assertEqual(bundle.points[1].speed_mps, 8.0)
            self.assertEqual(bundle.events[0].kind, "trip_start")
            self.assertEqual(bundle.clips[0].duration_ms, 4000)
            self.assertEqual(bundle.trip["started_at"], "2026-06-01T16:00:00Z")

    def test_storage_key_file_keeps_raw_bytes(self):
        # Leading and trailing bytes that bytes.strip() would remove.
        raw = b"\n" + bytes([7]) * 30 + b" "
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "storage.key"
            path.write_bytes(raw)
            loaded = load_key_file(str(path), "", "storage key")
            self.assertEqual(len(loaded), 32)
            self.assertTrue(loaded == raw)
            hex_path = Path(tmp) / "storage.hex"
            hex_path.write_text(bytes(range(32)).hex() + "\n", encoding="ascii")
            from_hex = load_key_file(str(hex_path), "", "storage key")
            self.assertEqual(len(from_hex), 32)
            self.assertTrue(from_hex == bytes(range(32)))

    def test_cpu_device_fallback(self):
        device = select_device("cpu")
        self.assertEqual(device.backend, "cpu")
        auto = select_device("auto")
        self.assertIn(auto.backend, {"cpu", "cuda", "mps"})


if __name__ == "__main__":
    unittest.main()
