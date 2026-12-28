"""Detect reviewable events from the track, recorded markers, and motion."""

from __future__ import annotations

import math

from .geo import format_time
from .metrics import (
    GPS_GAP_S,
    HARD_ACCEL_MPS2,
    HARD_BRAKE_MPS2,
    HARD_CORNER_MPS2,
    HIGH_SPEED_MPS,
    STOP_MIN_S,
    STOP_SPEED_MPS,
    Sample,
)
from .models import EventRecord, TripBundle


JOLT_G = 0.6


def detect_events(bundle: TripBundle, samples: list[Sample]) -> list[dict]:
    events: list[dict] = []
    for recorded in bundle.events:
        events.append(_from_recorded(recorded))
    events.extend(_clip_events(bundle))
    events.extend(_track_events(samples))
    events.extend(_motion_events(bundle))
    events.extend(_jolt_events(samples))
    events.sort(key=lambda event: event["at"])
    return _merge_neighbors(events)


def _from_recorded(event: EventRecord) -> dict:
    return {
        "at": format_time(event.at),
        "kind": event.kind,
        "source": "recorded",
        "severity": _recorded_severity(event.kind),
        "clip_id": event.clip_id,
        "detail": event.detail,
        "meaning": _recorded_meaning(event.kind),
    }


def _clip_events(bundle: TripBundle) -> list[dict]:
    events = []
    for clip in bundle.clips:
        if clip.locked and clip.started_at:
            events.append(
                {
                    "at": format_time(clip.started_at),
                    "kind": "locked_clip",
                    "source": "clip",
                    "severity": "high",
                    "clip_id": clip.clip_id,
                    "detail": clip.lock_reason or "locked",
                    "meaning": "This segment was kept because of a manual lock or an accelerometer spike.",
                }
            )
    return events


def _track_events(samples: list[Sample]) -> list[dict]:
    if len(samples) < 2:
        return []
    events: list[dict] = []
    events.extend(_threshold_runs(samples, "hard_brake", lambda s: s.accel_mps2 is not None and s.accel_mps2 <= HARD_BRAKE_MPS2, 0.8))
    events.extend(_threshold_runs(samples, "hard_accel", lambda s: s.accel_mps2 is not None and s.accel_mps2 >= HARD_ACCEL_MPS2, 0.8))
    events.extend(
        _threshold_runs(
            samples,
            "hard_corner",
            lambda s: s.lateral_mps2 is not None and abs(s.lateral_mps2) >= HARD_CORNER_MPS2 and s.speed_mps >= 4.0,
            0.8,
        )
    )
    events.extend(_stops(samples))
    events.extend(_gaps(samples))
    events.extend(_high_speed(samples))
    return events


def _threshold_runs(samples: list[Sample], kind: str, predicate, min_s: float) -> list[dict]:
    events = []
    start = None
    peak = None
    for sample in samples:
        if predicate(sample):
            if start is None:
                start = sample
                peak = sample
            else:
                peak = _more_extreme(kind, peak, sample)
            continue
        if start is not None and peak is not None:
            duration = sample.t - start.t
            if duration >= min_s:
                events.append(_span_event(kind, start, peak, duration))
        start = None
        peak = None
    if start is not None and peak is not None:
        duration = samples[-1].t - start.t
        if duration >= min_s:
            events.append(_span_event(kind, start, peak, duration))
    return events


def _more_extreme(kind: str, current: Sample, candidate: Sample) -> Sample:
    if kind == "hard_brake":
        return candidate if (candidate.accel_mps2 or 0) < (current.accel_mps2 or 0) else current
    if kind == "hard_accel":
        return candidate if (candidate.accel_mps2 or 0) > (current.accel_mps2 or 0) else current
    return candidate if abs(candidate.lateral_mps2 or 0) > abs(current.lateral_mps2 or 0) else current


def _span_event(kind: str, start: Sample, peak: Sample, duration: float) -> dict:
    if kind == "hard_brake":
        value = peak.accel_mps2
        meaning = "Speed fell quickly. GPS speed can lag a real brake, so review the clip."
    elif kind == "hard_accel":
        value = peak.accel_mps2
        meaning = "Speed rose quickly. This is a GPS-derived flag, not a throttle reading."
    else:
        value = peak.lateral_mps2
        meaning = "Heading changed quickly while moving. Lateral acceleration is estimated from speed and heading."
    return {
        "at": format_time(start.at),
        "kind": kind,
        "source": "track",
        "severity": "medium",
        "clip_id": None,
        "detail": f"peak {value:.2f}, {duration:.1f}s",
        "value": round(float(value), 3) if value is not None else None,
        "duration_s": round(duration, 2),
        "lat": round(start.lat, 6),
        "lon": round(start.lon, 6),
        "meaning": meaning,
    }


def _stops(samples: list[Sample]) -> list[dict]:
    events = []
    start = None
    for sample in samples:
        stopped = sample.speed_mps < STOP_SPEED_MPS
        if stopped and start is None:
            start = sample
        elif not stopped and start is not None:
            duration = sample.t - start.t
            if duration >= STOP_MIN_S:
                events.append(_stop_event(start, duration))
            start = None
    if start is not None:
        duration = samples[-1].t - start.t
        if duration >= STOP_MIN_S:
            events.append(_stop_event(start, duration))
    return events


def _stop_event(start: Sample, duration: float) -> dict:
    return {
        "at": format_time(start.at),
        "kind": "stop",
        "source": "track",
        "severity": "low",
        "clip_id": None,
        "detail": f"stopped {duration:.0f}s",
        "duration_s": round(duration, 1),
        "lat": round(start.lat, 6),
        "lon": round(start.lon, 6),
        "meaning": "Speed stayed near zero. This can be a light, traffic, or a park. The setup cannot tell which.",
    }


def _gaps(samples: list[Sample]) -> list[dict]:
    events = []
    for index in range(1, len(samples)):
        dt = samples[index].t - samples[index - 1].t
        if dt > GPS_GAP_S:
            events.append(
                {
                    "at": format_time(samples[index - 1].at),
                    "kind": "gps_gap",
                    "source": "track",
                    "severity": "low",
                    "clip_id": None,
                    "detail": f"{dt:.1f}s without a fix",
                    "duration_s": round(dt, 2),
                    "meaning": "The track has a hole. Distance and speed across the hole are uncertain.",
                }
            )
    return events


def _high_speed(samples: list[Sample]) -> list[dict]:
    events = []
    start = None
    peak = 0.0
    for sample in samples:
        if sample.speed_mps >= HIGH_SPEED_MPS:
            if start is None:
                start = sample
                peak = sample.speed_mps
            else:
                peak = max(peak, sample.speed_mps)
            continue
        if start is not None:
            events.append(_speed_event(start, peak, sample.t - start.t))
            start = None
    if start is not None:
        events.append(_speed_event(start, peak, samples[-1].t - start.t))
    return events


def _speed_event(start: Sample, peak: float, duration: float) -> dict:
    return {
        "at": format_time(start.at),
        "kind": "high_speed",
        "source": "track",
        "severity": "medium",
        "clip_id": None,
        "detail": f"peak {peak:.1f} m/s for {duration:.0f}s",
        "value": round(peak, 2),
        "duration_s": round(duration, 1),
        "lat": round(start.lat, 6),
        "lon": round(start.lon, 6),
        "meaning": "Speed passed a review threshold. The posted limit is unknown without a map the owner supplies.",
    }


def _motion_events(bundle: TripBundle) -> list[dict]:
    if not bundle.motion:
        return []
    events = []
    for sample in bundle.motion:
        axes = [sample.ax, sample.ay, sample.az]
        if any(axis is None for axis in axes):
            continue
        magnitude = math.sqrt(sum(axis * axis for axis in axes))
        # A phone at rest reads about gravity. A spike well above that is a review event.
        if magnitude >= 25.0:
            events.append(
                {
                    "at": format_time(sample.at),
                    "kind": "motion_spike",
                    "source": "motion",
                    "severity": "high",
                    "clip_id": None,
                    "detail": f"{magnitude:.1f} m/s^2",
                    "value": round(magnitude, 2),
                    "meaning": "A continuous motion log showed a large acceleration. The default capture design stores only the lock event, not this log.",
                }
            )
    return events


def _jolt_events(samples: list[Sample]) -> list[dict]:
    """Peaks with gravity removed, recorded by the phone beside each GPS fix."""
    return [
        {
            "at": format_time(sample.at),
            "kind": "jolt",
            "source": "motion",
            "severity": "medium",
            "clip_id": None,
            "detail": f"{sample.peak_accel_g:.2f} g",
            "meaning": "The phone felt a sharp bump, brake, or swerve. Check the clip.",
            "lat": round(sample.lat, 6),
            "lon": round(sample.lon, 6),
        }
        for sample in samples
        if sample.peak_accel_g is not None and sample.peak_accel_g >= JOLT_G
    ]


def _merge_neighbors(events: list[dict]) -> list[dict]:
    merged: list[dict] = []
    for event in events:
        if (
            merged
            and event["kind"] == merged[-1]["kind"]
            and event["source"] == merged[-1]["source"]
            and event["kind"] in {"hard_brake", "hard_accel", "hard_corner", "high_speed", "motion_spike", "jolt"}
            and _seconds_apart(merged[-1]["at"], event["at"]) <= 2.0
        ):
            continue
        merged.append(event)
    return merged


def _seconds_apart(left: str, right: str) -> float:
    from .geo import parse_time

    return abs((parse_time(right) - parse_time(left)).total_seconds())


def _recorded_severity(kind: str) -> str:
    if kind in {"incident_lock", "storage_floor"}:
        return "high"
    if kind in {"camera_gap_start", "thermal"}:
        return "medium"
    return "low"


def _recorded_meaning(kind: str) -> str:
    return {
        "trip_start": "The trip started.",
        "trip_end": "The trip ended.",
        "incident_lock": "The current and previous segments were locked after a manual tap or an accelerometer spike.",
        "camera_gap_start": "Video stopped. The track may still have continued.",
        "camera_gap_end": "Video resumed.",
        "thermal": "The phone reported thermal pressure.",
        "storage_floor": "Free space fell to the storage floor.",
    }.get(kind, "Recorded trip marker.")
