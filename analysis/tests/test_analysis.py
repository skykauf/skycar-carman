import json
import tempfile
import unittest
from pathlib import Path

from skycar_analysis.analyze import analyze_trip
from skycar_analysis.crypto import open_object, seal_object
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
        self.assertTrue(blob.startswith(b"SKYC"))
        _header, plain = open_object(blob, key)
        self.assertEqual(plain, b"road-bytes")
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

    def test_cpu_device_fallback(self):
        device = select_device("cpu")
        self.assertEqual(device.backend, "cpu")
        auto = select_device("auto")
        self.assertIn(auto.backend, {"cpu", "cuda", "mps"})


if __name__ == "__main__":
    unittest.main()
