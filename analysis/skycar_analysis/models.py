"""In-memory records used by ingest and analysis."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class TrackPoint:
    at: datetime
    lat: float
    lon: float
    speed_mps: float | None = None
    course_deg: float | None = None
    h_accuracy_m: float | None = None
    altitude_m: float | None = None
    peak_accel_g: float | None = None
    peak_rotation_dps: float | None = None


@dataclass
class ClipRecord:
    clip_id: str
    trip_id: str
    index: int
    started_at: datetime | None
    ended_at: datetime | None
    duration_ms: int | None
    codec: str | None
    width: int | None
    height: int | None
    fps: float | None
    has_audio: bool | None
    locked: bool
    lock_reason: str | None
    media_path: str | None
    sealed: bool
    notes: list[str] = field(default_factory=list)


@dataclass
class EventRecord:
    event_id: str | None
    trip_id: str
    clip_id: str | None
    at: datetime
    kind: str
    detail: str
    source: str


@dataclass
class MotionSample:
    at: datetime
    ax: float | None = None
    ay: float | None = None
    az: float | None = None
    gx: float | None = None
    gy: float | None = None
    gz: float | None = None


@dataclass
class TripBundle:
    trip_id: str
    source_dir: str
    layout: str
    trip: dict[str, Any]
    clips: list[ClipRecord]
    events: list[EventRecord]
    points: list[TrackPoint]
    motion: list[MotionSample]
    warnings: list[str] = field(default_factory=list)
