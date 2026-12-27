import json
import tempfile
import unittest
from pathlib import Path

from skycar_analysis.crypto import seal_at_rest
from skycar_analysis.home import analyze_ready, init_local, load_home_config, open_review, status
from skycar_analysis.synth import CHUNK_ID, CLIP_ID, TRIP_ID, write_synthetic_trip


class HomeWatchTests(unittest.TestCase):
    def test_watches_landed_trip_and_reruns(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / "analysis" / "local"
            init_local(local)
            archive = bytes([5]) * 32
            storage = bytes([6]) * 32
            (local / "archive.key").write_bytes(archive)
            storage_key = root / "storage.key"
            storage_key.write_bytes(storage)
            store = root / "store"
            fixture = root / "fixture"
            trip = write_synthetic_trip(fixture, sealed=True, archive_key=archive)
            landed = store / "devices" / "dev" / "trips" / TRIP_ID
            landed.parent.mkdir(parents=True)
            trip.rename(landed)
            for sealed in landed.rglob("*.sealed"):
                sealed.write_bytes(seal_at_rest(storage, sealed.read_bytes()))
            (landed / "manifest.json").write_text(
                json.dumps(
                    {
                        "clips": [{"id": CLIP_ID, "sha256": "00"}],
                        "track_chunks": [{"id": CHUNK_ID, "sha256": "00"}],
                    }
                ),
                encoding="utf-8",
            )
            config = local / "config.toml"
            config.write_text(
                "\n".join(
                    [
                        f'storage_root = "{store}"',
                        f'output_dir = "{local / "out"}"',
                        f'archive_key = "{local / "archive.key"}"',
                        f'storage_key = "{storage_key}"',
                        'device = "cpu"',
                        "frames = 2",
                        "poll_seconds = 1",
                        'review_host = "127.0.0.1"',
                        "review_port = 8765",
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            cfg = load_home_config(config)
            first = analyze_ready(cfg)
            self.assertEqual(first[0]["status"], "analyzed")
            report = status(cfg)
            self.assertEqual(report["counts"]["analyzed"], 1)
            self.assertTrue(Path(open_review(cfg)).is_file())
            again = analyze_ready(cfg, only=TRIP_ID, force=True)
            self.assertEqual(again[0]["status"], "analyzed")

    def test_incomplete_manifest_waits(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            local = root / "local"
            init_local(local)
            (local / "archive.key").write_bytes(bytes([1]) * 32)
            store = root / "store"
            trip = store / "devices" / "dev" / "trips" / TRIP_ID
            trip.mkdir(parents=True)
            (trip / "trip.json").write_text(json.dumps({"trip_id": TRIP_ID, "ended_at": "2026-06-01T16:02:00Z"}))
            (trip / "manifest.json").write_text(json.dumps({"clips": [{"id": CLIP_ID}], "track_chunks": []}))
            config = local / "config.toml"
            config.write_text(
                "\n".join(
                    [
                        f'storage_root = "{store}"',
                        f'output_dir = "{local / "out"}"',
                        f'archive_key = "{local / "archive.key"}"',
                        f'storage_key = "{local / "missing.key"}"',
                        'device = "cpu"',
                        "",
                    ]
                ),
                encoding="utf-8",
            )
            result = analyze_ready(load_home_config(config))
            self.assertEqual(result[0]["status"], "waiting")


if __name__ == "__main__":
    unittest.main()
