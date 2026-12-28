import tempfile
import unittest
from pathlib import Path

from skycar_analysis.enrich import enrich
from skycar_analysis.offmap import MapWriter, OfflineMap, parse_mph


class OfflineMapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "map.sqlite"
        writer = MapWriter(path)
        writer.address(12.0, 45.0, "1 Fixture Street", "Testville")
        writer.road(12.0, 45.0001, 12.01, 45.0001, "Fixture Street", 25)
        writer.road(12.005, 44.99, 12.005, 45.01, "Cross Road", 65)
        writer.control(12.0, 45.0001, "stop")
        writer.close()
        self.map = OfflineMap(path)

    def tearDown(self):
        self.map.close()
        self.tmp.cleanup()

    def test_address_road_and_fallback(self):
        self.assertEqual(self.map.address(12.0001, 45.0), "1 Fixture Street, Testville")
        self.assertEqual(self.map.address(12.003, 45.0001), "Fixture Street, Testville")
        self.assertIsNone(self.map.address(13.0, 45.0))
        self.assertEqual(self.map.road(12.005, 45.0001, 0.0)["name"], "Fixture Street")
        self.assertEqual(self.map.road(12.005, 45.0001, 90.0)["name"], "Cross Road")
        self.assertEqual(self.map.control(12.0, 45.0001), "stop")

    def test_over_limit_and_stop_sign(self):
        rows = [
            {"at": f"2026-01-01T00:00:{i:02d}Z", "lat": 12.001 + i * 0.0001, "lon": 45.0001,
             "speed_mps": 18.0, "course_deg": 0.0, "h_accuracy_m": 5.0}
            for i in range(10)
        ]
        metrics = {"start": {"lat": 12.0, "lon": 45.0}, "end": None}
        events = [{"at": "2026-01-01T00:00:00Z", "kind": "stop", "detail": "stopped 9s",
                   "lat": 12.0, "lon": 45.0001}]
        enrich(self.map, rows, metrics, events)
        self.assertEqual(metrics["start"]["address"], "1 Fixture Street, Testville")
        over = [event for event in events if event["kind"] == "over_limit"]
        self.assertEqual(len(over), 1)
        self.assertEqual(over[0]["detail"], "40 mph in a 25 zone")
        self.assertIn("stopped 9s, at a stop sign", [event["detail"] for event in events])

    def test_maxspeed_units(self):
        self.assertEqual(parse_mph("30 mph"), 30)
        self.assertEqual(parse_mph("50"), 31)
        self.assertIsNone(parse_mph("signals"))
