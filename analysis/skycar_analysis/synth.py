"""Build a synthetic trip for tests and a first local run.

Coordinates are fictional. No real footage is included.
"""

from __future__ import annotations

import json
import math
import subprocess
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .crypto import seal_object
from .geo import format_time

TRIP_ID = "11111111-1111-4111-8111-111111111111"
DEVICE_ID = "22222222-2222-4222-8222-222222222222"
CLIP_ID = "33333333-3333-4333-8333-333333333333"
CHUNK_ID = "44444444-4444-4444-8444-444444444444"


def write_synthetic_trip(root: Path, *, sealed: bool = False, archive_key: bytes | None = None) -> Path:
    trip_dir = root / "trips" / TRIP_ID
    (trip_dir / "tracks").mkdir(parents=True, exist_ok=True)
    (trip_dir / "clips").mkdir(parents=True, exist_ok=True)
    start = datetime(2026, 6, 1, 16, 0, tzinfo=timezone.utc)
    points = _points(start)
    ended = points[-1]["at"]
    trip = {
        "trip_id": TRIP_ID,
        "device_id": DEVICE_ID,
        "started_at": format_time(start),
        "ended_at": ended,
        "start_reason": "manual",
        "end_reason": "manual",
        "distance_m": None,
        "clip_count": 1,
        "video_gap_count": 1,
        "upload_state": "confirmed",
        "locked": True,
    }
    (trip_dir / "trip.json").write_text(json.dumps(trip, indent=2) + "\n", encoding="utf-8")
    events = [
        _event(start, "trip_start", "manual"),
        _event(start + timedelta(seconds=70), "camera_gap_start", "background"),
        _event(start + timedelta(seconds=85), "camera_gap_end", "foreground"),
        _event(start + timedelta(seconds=48), "incident_lock", "accelerometer"),
        _event(datetime.fromisoformat(ended.replace("Z", "+00:00")), "trip_end", "manual"),
    ]
    (trip_dir / "events.jsonl").write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
    track_bytes = (json.dumps({"points": points}) + "\n").encode("utf-8")
    clip_meta = {
        "clip_id": CLIP_ID,
        "trip_id": TRIP_ID,
        "index": 0,
        "started_at": format_time(start),
        "ended_at": format_time(start + timedelta(seconds=8)),
        "duration_ms": 8000,
        "codec": "h264",
        "width": 320,
        "height": 180,
        "fps": 10,
        "has_audio": False,
        "locked": True,
        "lock_reason": "impact",
    }
    (trip_dir / "clips" / f"{CLIP_ID}.json").write_text(json.dumps(clip_meta, indent=2) + "\n", encoding="utf-8")
    video_path = trip_dir / "clips" / f"{CLIP_ID}.mp4"
    _write_video(video_path)
    if sealed:
        if archive_key is None:
            raise ValueError("archive key required to write a sealed fixture")
        sealed_track = seal_object(track_bytes, archive_key=archive_key, object_id=uuid.UUID(CHUNK_ID))
        (trip_dir / "tracks" / f"{CHUNK_ID}.sealed").write_bytes(sealed_track)
        sealed_clip = seal_object(video_path.read_bytes(), archive_key=archive_key, object_id=uuid.UUID(CLIP_ID))
        (trip_dir / "clips" / f"{CLIP_ID}.sealed").write_bytes(sealed_clip)
        video_path.unlink()
    else:
        (trip_dir / "tracks" / f"{CHUNK_ID}.json").write_bytes(track_bytes)
    return trip_dir


def _points(start: datetime) -> list[dict]:
    """About three minutes: pull away, cruise, hard brake, stop, turn, cruise."""
    points = []
    lat = 12.3400
    lon = 45.6700
    heading = 90.0
    # speeds in m/s at 1 Hz
    speeds = (
        [0.0] * 6
        + [i * 1.2 for i in range(1, 11)]
        + [14.0] * 25
        + [14.0 - i * 3.6 for i in range(1, 5)]
        + [0.2] * 12
        + [2.0 + i * 0.6 for i in range(8)]
        + [8.0] * 16
        + [12.0] * 40
        + [6.0] * 10
        + [0.0] * 8
    )
    for index, speed in enumerate(speeds):
        if 70 <= index < 86:
            heading = (heading + 6.0) % 360.0
        distance = speed * 1.0
        # Move along heading. 1 deg lat ~ 111320 m.
        lat += (distance * math.cos(math.radians(heading))) / 111320.0
        lon += (distance * math.sin(math.radians(heading))) / (111320.0 * math.cos(math.radians(lat)))
        stamp = start + timedelta(seconds=index)
        points.append(
            {
                "at": format_time(stamp),
                "lat": round(lat, 7),
                "lon": round(lon, 7),
                "speed_mps": round(speed, 3),
                "course_deg": round(heading, 2),
                "h_accuracy_m": 4.5,
                "altitude_m": round(20.0 + 0.04 * index, 2),
            }
        )
    return points


def _event(stamp: datetime, kind: str, detail: str) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "trip_id": TRIP_ID,
        "clip_id": CLIP_ID if kind == "incident_lock" else None,
        "at": format_time(stamp),
        "kind": kind,
        "detail": detail,
    }


def _write_video(path: Path) -> None:
    command = [
        "ffmpeg",
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "testsrc=size=320x180:rate=10",
        "-t",
        "8",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(path),
        "-y",
    ]
    subprocess.run(command, check=True)
