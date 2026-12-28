"""Run one trip through metrics, events, and local models."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .device import select_device
from .enrich import enrich
from .events import detect_events
from .geo import format_time
from .metrics import Sample, build_samples, trip_metrics
from .models import TripBundle
from .models_ml import SEQ_FEATURES, SEQ_WINDOW, LocalModels, frame_signals
from .offmap import OfflineMap
from .video import ffmpeg_available, probe_video, sample_frames, write_thumbnail


def analyze_trip(
    bundle: TripBundle,
    output_dir: Path,
    *,
    device_prefer: str | None = None,
    frame_count: int = 6,
    map_path: Path | None = None,
) -> dict:
    samples = build_samples(bundle.points)
    metrics = trip_metrics(bundle, samples)
    events = detect_events(bundle, samples)
    device = select_device(device_prefer)
    models = LocalModels(device)
    sequence = _sequence_summary(models, samples)
    vision = _vision_summary(models, bundle, output_dir, frame_count)
    events.extend(sequence.get("events", []))
    events.extend(vision.get("events", []))
    events.sort(key=lambda event: event["at"])
    rows = [_sample_row(sample) for sample in samples]
    limits = list(LIMITS)
    if map_path and Path(map_path).is_file():
        offmap = OfflineMap(map_path)
        try:
            enrich(offmap, rows, metrics, events)
        finally:
            offmap.close()
        limits[0] = MAP_LIMIT
    if any(row.get("peak_accel_g") is not None for row in rows):
        limits = [MOTION_LIMIT if item.startswith("A continuous accelerometer") else item for item in limits]
    summary = {
        "trip_id": bundle.trip_id,
        "layout": bundle.layout,
        "device": {"name": device.name, "backend": device.backend, "detail": device.detail},
        "metrics": metrics,
        "event_count": len(events),
        "sequence": {key: value for key, value in sequence.items() if key != "events"},
        "vision": {key: value for key, value in vision.items() if key != "events"},
        "warnings": bundle.warnings + vision.get("warnings", []),
        "limits": limits,
    }
    return {
        "summary": summary,
        "metrics": metrics,
        "events": events,
        "track": _geojson(samples),
        "samples": rows,
    }


def _sequence_summary(models: LocalModels, samples: list[Sample]) -> dict:
    windows = _windows(samples)
    if not windows:
        return {"window_count": 0, "labels": {}, "events": []}
    features = np.stack([item[1] for item in windows])
    labels = models.classify_sequence(features)
    counts: dict[str, int] = {}
    events = []
    for (sample, _feature), label in zip(windows, labels):
        counts[label["label"]] = counts.get(label["label"], 0) + 1
        if label["label"] in {"brake", "accel", "turn"} and label["confidence"] >= 0.7:
            events.append(
                {
                    "at": format_time(sample.at),
                    "kind": f"sequence_{label['label']}",
                    "source": "sequence_model",
                    "severity": "low",
                    "clip_id": None,
                    "detail": f"confidence {label['confidence']}",
                    "meaning": "The track-window model marked this stretch. Confirm it against the speed trace and the clip.",
                    "lat": round(sample.lat, 6),
                    "lon": round(sample.lon, 6),
                }
            )
    return {
        "window_count": len(windows),
        "labels": counts,
        "backend": models.device.backend,
        "events": _thin(events),
    }


def _windows(samples: list[Sample]) -> list[tuple[Sample, np.ndarray]]:
    rows = []
    matrix = []
    previous_course = None
    for sample in samples:
        heading_delta = 0.0
        if previous_course is not None and sample.course_deg is not None:
            from .geo import heading_delta_deg

            heading_delta = heading_delta_deg(previous_course, sample.course_deg)
        if sample.course_deg is not None:
            previous_course = sample.course_deg
        matrix.append(
            [
                sample.speed_mps,
                sample.accel_mps2 or 0.0,
                sample.yaw_rate_dps or 0.0,
                sample.lateral_mps2 or 0.0,
                heading_delta,
                1.0,
            ]
        )
    data = np.asarray(matrix, dtype=np.float32)
    if len(data) < SEQ_WINDOW:
        return []
    from .models_ml import sequence_features

    step = max(1, SEQ_WINDOW // 2)
    for start in range(0, len(data) - SEQ_WINDOW + 1, step):
        window = data[start : start + SEQ_WINDOW].copy()
        if window.shape[1] != SEQ_FEATURES:
            continue
        rows.append((samples[start + SEQ_WINDOW - 1], sequence_features(window)))
    return rows


def _vision_summary(models: LocalModels, bundle: TripBundle, output_dir: Path, frame_count: int) -> dict:
    warnings: list[str] = []
    if not ffmpeg_available():
        warnings.append("ffmpeg is not installed; clip frames were not sampled")
        return {"clips": [], "warnings": warnings, "events": []}
    clip_rows = []
    events = []
    thumbs = output_dir / "trips" / bundle.trip_id / "thumbs"
    for clip in bundle.clips:
        if not clip.media_path:
            clip_rows.append({"clip_id": clip.clip_id, "sampled": 0, "note": "no decrypted video"})
            continue
        path = Path(clip.media_path)
        probe = probe_video(path)
        frames = sample_frames(path, frame_count)
        labels = models.classify_frames(frames)
        counts: dict[str, int] = {}
        for index, (frame, label) in enumerate(zip(frames, labels)):
            counts[label["label"]] = counts.get(label["label"], 0) + 1
            thumb = thumbs / f"{clip.clip_id}-{index}.png"
            try:
                write_thumbnail(frame, thumb)
            except Exception:
                warnings.append(f"could not write a thumbnail for {clip.clip_id}")
            if label["label"] in {"low_light", "obstructed", "glare"} and label["confidence"] >= 0.6:
                when = clip.started_at
                events.append(
                    {
                        "at": format_time(when) if when else "1970-01-01T00:00:00Z",
                        "kind": f"vision_{label['label']}",
                        "source": "vision_model",
                        "severity": "low",
                        "clip_id": clip.clip_id,
                        "detail": f"frame {index}, confidence {label['confidence']}",
                        "meaning": _vision_meaning(label["label"]),
                        "signals": frame_signals(frame),
                    }
                )
        clip_rows.append(
            {
                "clip_id": clip.clip_id,
                "index": clip.index,
                "started_at": format_time(clip.started_at) if clip.started_at else None,
                "sampled": len(frames),
                "labels": counts,
                "probe": probe,
                "locked": clip.locked,
            }
        )
    return {
        "clips": clip_rows,
        "backend": models.device.backend,
        "warnings": warnings,
        "events": events,
    }


def _vision_meaning(label: str) -> str:
    return {
        "low_light": "Sampled frames were dark. Night driving and a covered lens can look similar.",
        "obstructed": "Sampled frames had little usable road texture. Check the dock aim and the glass.",
        "glare": "Sampled frames had a bright blown region. Sun or headlights may hide the road.",
    }.get(label, "Frame review flag.")


def _geojson(samples: list[Sample]) -> dict:
    coordinates = [[sample.lon, sample.lat] for sample in samples]
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"kind": "track"},
                "geometry": {"type": "LineString", "coordinates": coordinates},
            }
        ],
    }


def _sample_row(sample: Sample) -> dict:
    return {
        "at": format_time(sample.at),
        "lat": round(sample.lat, 6),
        "lon": round(sample.lon, 6),
        "speed_mps": round(sample.speed_mps, 3),
        "course_deg": None if sample.course_deg is None else round(sample.course_deg, 1),
        "accel_mps2": None if sample.accel_mps2 is None else round(sample.accel_mps2, 3),
        "lateral_mps2": None if sample.lateral_mps2 is None else round(sample.lateral_mps2, 3),
        "altitude_m": sample.altitude_m,
        "h_accuracy_m": sample.h_accuracy_m,
        "speed_source": sample.speed_source,
        "peak_accel_g": sample.peak_accel_g,
        "peak_rotation_dps": sample.peak_rotation_dps,
    }


def _thin(events: list[dict], gap_s: float = 6.0) -> list[dict]:
    kept: list[dict] = []
    from .geo import parse_time

    for event in events:
        if kept and event["kind"] == kept[-1]["kind"]:
            delta = abs((parse_time(event["at"]) - parse_time(kept[-1]["at"])).total_seconds())
            if delta < gap_s:
                continue
        kept.append(event)
    return kept


MAP_LIMIT = (
    "Speed limits, stop signs, and signals come from OpenStreetMap and can be missing or out of date."
)
MOTION_LIMIT = (
    "Motion is kept as one peak per GPS fix while the camera session runs, not as a continuous waveform."
)

LIMITS = [
    "Posted speed limits, stop signs, and signals are unknown unless a later offline map is added.",
    "The rear camera does not show the cabin, the driver, or a seatbelt.",
    "Microphone audio is off while CarPlay is connected, so cabin sound is usually absent.",
    "Video stops when Skycar leaves the foreground. The track may continue across that gap.",
    "A continuous accelerometer log is not part of the current capture design. Incident lock records only that a spike or a tap happened.",
    "GPS speed and heading are not wheel speed or steering angle.",
    "This suite does not upload footage and does not write results to Apple Photos or Google Photos.",
]
