"""Derived driving metrics from the recorded track, clips, and events."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from .geo import bearing_deg, format_time, haversine_m, heading_delta_deg, light_label, solar_elevation_deg
from .models import TrackPoint, TripBundle

# Review thresholds. These are telematics flags, not legal findings.
HARD_BRAKE_MPS2 = -3.0
HARD_ACCEL_MPS2 = 2.5
HARD_CORNER_MPS2 = 3.5
STOP_SPEED_MPS = 0.8
MOVING_SPEED_MPS = 1.5
STOP_MIN_S = 8.0
GPS_GAP_S = 5.0
LOW_ACCURACY_M = 40.0
HIGH_SPEED_MPS = 31.3  # about 70 mph, a review flag only


@dataclass
class Sample:
    at: object
    t: float
    lat: float
    lon: float
    speed_mps: float
    course_deg: float | None
    h_accuracy_m: float | None
    altitude_m: float | None
    accel_mps2: float | None
    yaw_rate_dps: float | None
    lateral_mps2: float | None
    speed_source: str
    peak_accel_g: float | None = None
    peak_rotation_dps: float | None = None


def build_samples(points: list[TrackPoint]) -> list[Sample]:
    if not points:
        return []
    ordered = sorted(points, key=lambda point: point.at)
    t0 = ordered[0].at
    samples: list[Sample] = []
    for index, point in enumerate(ordered):
        speed, source = _speed(ordered, index)
        course = _course(ordered, index)
        samples.append(
            Sample(
                at=point.at,
                t=(point.at - t0).total_seconds(),
                lat=point.lat,
                lon=point.lon,
                speed_mps=speed,
                course_deg=course,
                h_accuracy_m=point.h_accuracy_m,
                altitude_m=point.altitude_m,
                accel_mps2=None,
                yaw_rate_dps=None,
                lateral_mps2=None,
                speed_source=source,
                peak_accel_g=point.peak_accel_g,
                peak_rotation_dps=point.peak_rotation_dps,
            )
        )
    for index in range(1, len(samples)):
        prev = samples[index - 1]
        cur = samples[index]
        dt = cur.t - prev.t
        if dt <= 0:
            continue
        cur.accel_mps2 = (cur.speed_mps - prev.speed_mps) / dt
        if prev.course_deg is not None and cur.course_deg is not None:
            cur.yaw_rate_dps = heading_delta_deg(prev.course_deg, cur.course_deg) / dt
            speed = (prev.speed_mps + cur.speed_mps) / 2.0
            cur.lateral_mps2 = speed * math.radians(cur.yaw_rate_dps)
    return samples


def trip_metrics(bundle: TripBundle, samples: list[Sample]) -> dict:
    trip = bundle.trip
    duration_s = _duration_s(bundle, samples)
    distance_m = _distance_m(samples)
    moving = [sample for sample in samples if sample.speed_mps >= MOVING_SPEED_MPS]
    stopped = [sample for sample in samples if sample.speed_mps < STOP_SPEED_MPS]
    speeds = np.array([sample.speed_mps for sample in samples], dtype=float) if samples else np.array([])
    moving_speeds = np.array([sample.speed_mps for sample in moving], dtype=float) if moving else np.array([])
    accels = [sample.accel_mps2 for sample in samples if sample.accel_mps2 is not None]
    laterals = [abs(sample.lateral_mps2) for sample in samples if sample.lateral_mps2 is not None]
    accuracies = [sample.h_accuracy_m for sample in samples if sample.h_accuracy_m is not None]
    altitudes = [sample.altitude_m for sample in samples if sample.altitude_m is not None]
    gaps = _gps_gaps(samples)
    video = _video_coverage(bundle, duration_s)
    light = _light_summary(samples)
    motion = _motion_summary(bundle)
    return {
        "trip_id": bundle.trip_id,
        "started_at": trip.get("started_at") or (format_time(samples[0].at) if samples else None),
        "ended_at": trip.get("ended_at") or (format_time(samples[-1].at) if samples else None),
        "end_reason": trip.get("end_reason"),
        "duration_s": round(duration_s, 1),
        "distance_m": round(distance_m, 1),
        "distance_km": round(distance_m / 1000.0, 3),
        "moving_time_s": round(_sample_time(moving, samples), 1),
        "stopped_time_s": round(_sample_time(stopped, samples), 1),
        "avg_speed_mps": _round(float(speeds.mean()) if speeds.size else None),
        "avg_moving_speed_mps": _round(float(moving_speeds.mean()) if moving_speeds.size else None),
        "max_speed_mps": _round(float(speeds.max()) if speeds.size else None),
        "speed_p50_mps": _round(float(np.percentile(speeds, 50)) if speeds.size else None),
        "speed_p85_mps": _round(float(np.percentile(speeds, 85)) if speeds.size else None),
        "speed_p95_mps": _round(float(np.percentile(speeds, 95)) if speeds.size else None),
        "max_accel_mps2": _round(max(accels) if accels else None),
        "max_decel_mps2": _round(min(accels) if accels else None),
        "max_lateral_mps2": _round(max(laterals) if laterals else None),
        "elevation_gain_m": _round(_elevation_change(altitudes, up=True)),
        "elevation_loss_m": _round(_elevation_change(altitudes, up=False)),
        "min_altitude_m": _round(min(altitudes) if altitudes else None),
        "max_altitude_m": _round(max(altitudes) if altitudes else None),
        "heading_change_deg": _round(_heading_change(samples)),
        "track_point_count": len(samples),
        "gps_gap_count": len(gaps),
        "gps_gap_s": round(sum(gap["duration_s"] for gap in gaps), 1),
        "mean_h_accuracy_m": _round(float(np.mean(accuracies)) if accuracies else None),
        "max_h_accuracy_m": _round(max(accuracies) if accuracies else None),
        "low_accuracy_point_count": sum(1 for value in accuracies if value > LOW_ACCURACY_M),
        "speed_from_gps_count": sum(1 for sample in samples if sample.speed_source == "gps"),
        "speed_derived_count": sum(1 for sample in samples if sample.speed_source == "derived"),
        "clip_count": len(bundle.clips),
        "locked_clip_count": sum(1 for clip in bundle.clips if clip.locked),
        "video_duration_s": video["video_duration_s"],
        "video_coverage": video["video_coverage"],
        "recorded_video_gap_count": trip.get("video_gap_count"),
        "audio_clip_count": sum(1 for clip in bundle.clips if clip.has_audio),
        "start": _endpoint(samples[0]) if samples else None,
        "end": _endpoint(samples[-1]) if samples else None,
        "bounds": _bounds(samples),
        "light": light,
        "motion": motion,
        "speed_histogram_mps": _histogram(speeds),
    }


def _speed(points: list[TrackPoint], index: int) -> tuple[float, str]:
    point = points[index]
    if point.speed_mps is not None and point.speed_mps >= 0:
        return float(point.speed_mps), "gps"
    if index == 0:
        if len(points) == 1:
            return 0.0, "missing"
        nxt = points[1]
        dt = (nxt.at - point.at).total_seconds()
        if dt <= 0:
            return 0.0, "missing"
        return haversine_m(point.lat, point.lon, nxt.lat, nxt.lon) / dt, "derived"
    prev = points[index - 1]
    dt = (point.at - prev.at).total_seconds()
    if dt <= 0:
        return 0.0, "missing"
    return haversine_m(prev.lat, prev.lon, point.lat, point.lon) / dt, "derived"


def _course(points: list[TrackPoint], index: int) -> float | None:
    point = points[index]
    if point.course_deg is not None:
        return float(point.course_deg) % 360.0
    if index == 0:
        if len(points) < 2:
            return None
        nxt = points[1]
        if haversine_m(point.lat, point.lon, nxt.lat, nxt.lon) < 1.0:
            return None
        return bearing_deg(point.lat, point.lon, nxt.lat, nxt.lon)
    prev = points[index - 1]
    if haversine_m(prev.lat, prev.lon, point.lat, point.lon) < 1.0:
        return points[index - 1].course_deg
    return bearing_deg(prev.lat, prev.lon, point.lat, point.lon)


def _duration_s(bundle: TripBundle, samples: list[Sample]) -> float:
    started = bundle.trip.get("started_at")
    ended = bundle.trip.get("ended_at")
    if started and ended:
        from .geo import parse_time

        return max(0.0, (parse_time(str(ended)) - parse_time(str(started))).total_seconds())
    if len(samples) >= 2:
        return max(0.0, samples[-1].t - samples[0].t)
    return 0.0


def _distance_m(samples: list[Sample]) -> float:
    total = 0.0
    for index in range(1, len(samples)):
        prev = samples[index - 1]
        cur = samples[index]
        dt = cur.t - prev.t
        if dt <= 0 or dt > 30:
            continue
        step = haversine_m(prev.lat, prev.lon, cur.lat, cur.lon)
        # Drop implausible jumps from a bad fix.
        if step > max(80.0, (prev.speed_mps + cur.speed_mps) * dt * 2.5 + 25.0):
            continue
        total += step
    return total


def _sample_time(subset: list[Sample], samples: list[Sample]) -> float:
    if not subset or len(samples) < 2:
        return 0.0
    chosen = {id(sample) for sample in subset}
    total = 0.0
    for index in range(1, len(samples)):
        if id(samples[index]) in chosen or id(samples[index - 1]) in chosen:
            total += max(0.0, samples[index].t - samples[index - 1].t)
    return total


def _gps_gaps(samples: list[Sample]) -> list[dict]:
    gaps = []
    for index in range(1, len(samples)):
        dt = samples[index].t - samples[index - 1].t
        if dt > GPS_GAP_S:
            gaps.append({"duration_s": dt})
    return gaps


def _video_coverage(bundle: TripBundle, duration_s: float) -> dict:
    covered = 0.0
    for clip in bundle.clips:
        if clip.duration_ms:
            covered += clip.duration_ms / 1000.0
        elif clip.started_at and clip.ended_at:
            covered += max(0.0, (clip.ended_at - clip.started_at).total_seconds())
    coverage = None if duration_s <= 0 else round(min(1.0, covered / duration_s), 3)
    return {"video_duration_s": round(covered, 1), "video_coverage": coverage}


def _light_summary(samples: list[Sample]) -> dict:
    if not samples:
        return {"start": None, "end": None, "night_fraction": None}
    labels = []
    for sample in samples[:: max(1, len(samples) // 40)]:
        elevation = solar_elevation_deg(sample.lat, sample.lon, sample.at)
        labels.append(light_label(elevation))
    night = sum(1 for label in labels if label == "night")
    start_el = solar_elevation_deg(samples[0].lat, samples[0].lon, samples[0].at)
    end_el = solar_elevation_deg(samples[-1].lat, samples[-1].lon, samples[-1].at)
    return {
        "start": light_label(start_el),
        "end": light_label(end_el),
        "start_solar_elevation_deg": round(start_el, 1),
        "end_solar_elevation_deg": round(end_el, 1),
        "night_fraction": round(night / len(labels), 3) if labels else None,
    }


def _motion_summary(bundle: TripBundle) -> dict:
    if not bundle.motion:
        return {
            "present": False,
            "sample_count": 0,
            "note": "The capture design records an accelerometer spike only as an incident_lock event. A continuous motion log is used when motion.jsonl is present.",
        }
    magnitudes = []
    for sample in bundle.motion:
        axes = [sample.ax, sample.ay, sample.az]
        if any(axis is None for axis in axes):
            continue
        magnitudes.append(math.sqrt(sum(axis * axis for axis in axes)))
    if not magnitudes:
        return {"present": True, "sample_count": len(bundle.motion), "peak_accel_mps2": None}
    return {
        "present": True,
        "sample_count": len(bundle.motion),
        "peak_accel_mps2": round(max(magnitudes), 3),
        "mean_accel_mps2": round(float(np.mean(magnitudes)), 3),
    }


def _elevation_change(altitudes: list[float], up: bool) -> float | None:
    if len(altitudes) < 2:
        return None
    total = 0.0
    for index in range(1, len(altitudes)):
        delta = altitudes[index] - altitudes[index - 1]
        if up and delta > 0.8:
            total += delta
        if not up and delta < -0.8:
            total += -delta
    return total


def _heading_change(samples: list[Sample]) -> float | None:
    total = 0.0
    seen = False
    for index in range(1, len(samples)):
        prev = samples[index - 1].course_deg
        cur = samples[index].course_deg
        if prev is None or cur is None:
            continue
        total += abs(heading_delta_deg(prev, cur))
        seen = True
    return total if seen else None


def _endpoint(sample: Sample) -> dict:
    return {"lat": round(sample.lat, 6), "lon": round(sample.lon, 6), "at": format_time(sample.at)}


def _bounds(samples: list[Sample]) -> dict | None:
    if not samples:
        return None
    lats = [sample.lat for sample in samples]
    lons = [sample.lon for sample in samples]
    return {
        "min_lat": round(min(lats), 6),
        "max_lat": round(max(lats), 6),
        "min_lon": round(min(lons), 6),
        "max_lon": round(max(lons), 6),
    }


def _histogram(speeds: np.ndarray) -> list[dict]:
    if speeds.size == 0:
        return []
    edges = [0, 1.5, 5, 10, 15, 20, 25, 30, 40, 60]
    counts, _ = np.histogram(speeds, bins=edges)
    rows = []
    for index, count in enumerate(counts):
        rows.append({"from_mps": edges[index], "to_mps": edges[index + 1], "count": int(count)})
    return rows


def _round(value: float | None) -> float | None:
    if value is None:
        return None
    return round(float(value), 3)
