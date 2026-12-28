"""Load phone and home-server trip layouts.

Accepted layouts:

Phone, after the owner has decrypted, or still sealed::

    trips/{trip_id}/trip.json
    trips/{trip_id}/events.jsonl
    trips/{trip_id}/tracks/{chunk_id}.json | .jsonl | .sealed
    trips/{trip_id}/clips/{clip_id}.json
    trips/{trip_id}/clips/{clip_id}.mp4 | .mov | .sealed

Home server, same trip folder shape under::

    devices/{device_id}/trips/{trip_id}/

A materialized ``tracks/trip.gpx`` is used when chunk files are absent.
Optional ``motion.jsonl`` is read when present. The current capture design
does not require that file.
"""

from __future__ import annotations

import json
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from .crypto import SealError, open_stored
from .geo import parse_time
from .models import ClipRecord, EventRecord, MotionSample, TrackPoint, TripBundle

VIDEO_SUFFIXES = {".mp4", ".mov", ".m4v"}


def discover_trips(root: Path) -> list[Path]:
    root = root.resolve()
    if (root / "trip.json").is_file():
        return [root]
    found: list[Path] = []
    for trip_json in sorted(root.rglob("trip.json")):
        if "clips" in trip_json.parts or "tracks" in trip_json.parts:
            continue
        found.append(trip_json.parent)
    # Prefer the shallowest unique trip ids if both phone and server copies exist.
    by_id: dict[str, Path] = {}
    for path in found:
        trip_id = path.name.lower()
        previous = by_id.get(trip_id)
        if previous is None or len(path.parts) < len(previous.parts):
            by_id[trip_id] = path
    return [by_id[key] for key in sorted(by_id)]


def load_trip(
    trip_dir: Path,
    *,
    archive_key: bytes | None = None,
    storage_key: bytes | None = None,
    work_dir: Path | None = None,
) -> TripBundle:
    trip_dir = trip_dir.resolve()
    trip_path = trip_dir / "trip.json"
    if not trip_path.is_file():
        raise FileNotFoundError(f"no trip.json in {trip_dir}")
    trip = _normalize_trip(json.loads(trip_path.read_text(encoding="utf-8")))
    trip_id = str(trip.get("trip_id") or trip_dir.name)
    layout = _layout_name(trip_dir)
    warnings: list[str] = []
    scratch = work_dir or Path(tempfile.mkdtemp(prefix="skycar-open-"))

    points = _load_tracks(trip_dir, trip_id, archive_key, storage_key, scratch, warnings)
    events = _load_events(trip_dir, trip_id, trip, warnings)
    clips = _load_clips(trip_dir, trip_id, trip, archive_key, storage_key, scratch, warnings)
    motion = _load_motion(trip_dir, warnings)
    if not points:
        warnings.append("no track points were loaded")
    if not clips:
        warnings.append("no clips were found")
    return TripBundle(
        trip_id=trip_id,
        source_dir=str(trip_dir),
        layout=layout,
        trip=trip,
        clips=clips,
        events=events,
        points=points,
        motion=motion,
        warnings=warnings,
    )


def _layout_name(trip_dir: Path) -> str:
    parts = trip_dir.parts
    if "devices" in parts and "trips" in parts:
        return "home_server"
    if "trips" in parts:
        return "phone"
    return "trip_folder"


def _load_tracks(
    trip_dir: Path,
    trip_id: str,
    archive_key: bytes | None,
    storage_key: bytes | None,
    scratch: Path,
    warnings: list[str],
) -> list[TrackPoint]:
    tracks_dir = trip_dir / "tracks"
    points: list[TrackPoint] = []
    if tracks_dir.is_dir():
        chunk_files = sorted(
            path
            for path in tracks_dir.iterdir()
            if path.is_file() and path.name != "trip.gpx" and path.suffix in {".json", ".jsonl", ".sealed"}
        )
        sealed = [path for path in chunk_files if path.suffix == ".sealed"]
        plain = []
        for path in chunk_files:
            if path.suffix == ".sealed":
                continue
            if _looks_like_track_file(path):
                plain.append(path)
        chosen = plain or sealed
        for path in chosen:
            payload = _read_maybe_sealed(path, archive_key, storage_key, scratch, warnings)
            if payload is None:
                continue
            points.extend(_parse_track_payload(payload, path.name, warnings))
        if not points and (tracks_dir / "trip.gpx").is_file():
            points.extend(_parse_gpx(tracks_dir / "trip.gpx", warnings))
    points.sort(key=lambda point: point.at)
    return _dedupe_points(points)


def _parse_track_payload(payload: bytes, name: str, warnings: list[str]) -> list[TrackPoint]:
    text = payload.decode("utf-8")
    stripped = text.lstrip()
    records: list[dict]
    if stripped.startswith("["):
        records = json.loads(text)
    elif stripped.startswith("{"):
        obj = json.loads(text)
        if isinstance(obj.get("points"), list):
            records = obj["points"]
        else:
            records = [obj]
    else:
        records = [json.loads(line) for line in text.splitlines() if line.strip()]
    points: list[TrackPoint] = []
    for record in records:
        try:
            points.append(_point_from_record(_normalize_point(record)))
        except (KeyError, TypeError, ValueError):
            warnings.append(f"skipped a track point in {name}")
    return points


def _point_from_record(record: dict) -> TrackPoint:
    return TrackPoint(
        at=parse_time(str(record["at"])),
        lat=float(record["lat"]),
        lon=float(record["lon"]),
        speed_mps=_optional_float(record.get("speed_mps")),
        course_deg=_optional_float(record.get("course_deg")),
        h_accuracy_m=_optional_float(record.get("h_accuracy_m")),
        altitude_m=_optional_float(record.get("altitude_m")),
        peak_accel_g=_optional_float(record.get("peak_accel_g")),
        peak_rotation_dps=_optional_float(record.get("peak_rotation_dps")),
    )


def _parse_gpx(path: Path, warnings: list[str]) -> list[TrackPoint]:
    try:
        tree = ET.parse(path)
    except ET.ParseError:
        warnings.append(f"could not parse {path.name}")
        return []
    points: list[TrackPoint] = []
    for node in tree.findall(".//{*}trkpt"):
        try:
            lat = float(node.attrib["lat"])
            lon = float(node.attrib["lon"])
            time_node = node.find("{*}time")
            if time_node is None or not time_node.text:
                continue
            ele = node.find("{*}ele")
            speed = _extension_float(node, "speed")
            course = _extension_float(node, "course")
            points.append(
                TrackPoint(
                    at=parse_time(time_node.text),
                    lat=lat,
                    lon=lon,
                    speed_mps=speed,
                    course_deg=course,
                    altitude_m=float(ele.text) if ele is not None and ele.text else None,
                )
            )
        except (KeyError, TypeError, ValueError):
            warnings.append(f"skipped a GPX point in {path.name}")
    return points


def _extension_float(node: ET.Element, tag: str) -> float | None:
    found = node.find(f".//{{*}}{tag}")
    if found is None or found.text is None:
        return None
    try:
        return float(found.text)
    except ValueError:
        return None


def _dedupe_points(points: list[TrackPoint]) -> list[TrackPoint]:
    seen: set[tuple[str, float, float]] = set()
    unique: list[TrackPoint] = []
    for point in points:
        key = (point.at.isoformat(), round(point.lat, 7), round(point.lon, 7))
        if key in seen:
            continue
        seen.add(key)
        unique.append(point)
    return unique


def _load_events(trip_dir: Path, trip_id: str, trip: dict, warnings: list[str]) -> list[EventRecord]:
    records: list[dict] = []
    path = trip_dir / "events.jsonl"
    if path.is_file():
        records.extend(_json_objects(path.read_text(encoding="utf-8"), warnings))
    if not records and isinstance(trip.get("events"), list):
        records.extend(item for item in trip["events"] if isinstance(item, dict))
    events: list[EventRecord] = []
    for record in records:
        record = _normalize_event(record)
        try:
            events.append(
                EventRecord(
                    event_id=record.get("event_id"),
                    trip_id=str(record.get("trip_id") or trip_id),
                    clip_id=record.get("clip_id"),
                    at=parse_time(str(record["at"])),
                    kind=str(record.get("kind") or "unknown"),
                    detail=str(record.get("detail") or ""),
                    source="recorded",
                )
            )
        except (KeyError, TypeError, ValueError):
            warnings.append("skipped an event record")
    events.sort(key=lambda event: event.at)
    return events


def _load_clips(
    trip_dir: Path,
    trip_id: str,
    trip: dict,
    archive_key: bytes | None,
    storage_key: bytes | None,
    scratch: Path,
    warnings: list[str],
) -> list[ClipRecord]:
    clips_dir = trip_dir / "clips"
    meta_by_id: dict[str, dict] = {}
    for record in trip.get("clips") or []:
        if isinstance(record, dict):
            normalized = _normalize_clip(record)
            clip_id = str(normalized.get("clip_id") or "").lower()
            if clip_id:
                meta_by_id[clip_id] = normalized
    if clips_dir.is_dir():
        for path in clips_dir.glob("*.json"):
            try:
                record = _normalize_clip(json.loads(path.read_text(encoding="utf-8")))
            except json.JSONDecodeError:
                warnings.append(f"could not parse {path.name}")
                continue
            clip_id = str(record.get("clip_id") or path.stem).lower()
            merged = dict(meta_by_id.get(clip_id, {}))
            merged.update({key: value for key, value in record.items() if value is not None})
            meta_by_id[clip_id] = merged
    if not clips_dir.is_dir() and not meta_by_id:
        return []
    if not clips_dir.is_dir():
        clips_dir.mkdir(parents=True, exist_ok=True)

    media: dict[str, Path] = {}
    sealed_only: dict[str, Path] = {}
    for path in clips_dir.iterdir():
        if not path.is_file():
            continue
        if path.suffix in VIDEO_SUFFIXES:
            media[path.stem.lower()] = path
        elif path.suffix == ".sealed":
            sealed_only[path.stem.lower()] = path
        elif path.suffix == ".capture":
            warnings.append(f"{path.name} is raw capture; seal and remove it before archive analysis")

    clip_ids = sorted(set(meta_by_id) | set(media) | set(sealed_only), key=_clip_sort_key(meta_by_id))
    clips: list[ClipRecord] = []
    for order, clip_id in enumerate(clip_ids):
        record = meta_by_id.get(clip_id, {})
        media_path = media.get(clip_id)
        sealed = False
        notes: list[str] = []
        if media_path is None and clip_id in sealed_only:
            opened = _open_sealed_file(
                sealed_only[clip_id], archive_key, storage_key, scratch, warnings, suffix=".mp4"
            )
            if opened is not None:
                media_path = opened
                sealed = True
            else:
                sealed = True
                notes.append("sealed clip was not decrypted")
        clips.append(
            ClipRecord(
                clip_id=clip_id,
                trip_id=str(record.get("trip_id") or trip_id),
                index=int(record.get("index", order)),
                started_at=_optional_time(record.get("started_at")),
                ended_at=_optional_time(record.get("ended_at")),
                duration_ms=_optional_int(record.get("duration_ms")),
                codec=record.get("codec"),
                width=_optional_int(record.get("width")),
                height=_optional_int(record.get("height")),
                fps=_optional_float(record.get("fps")),
                has_audio=record.get("has_audio"),
                locked=bool(record.get("locked")),
                lock_reason=record.get("lock_reason"),
                media_path=str(media_path) if media_path else None,
                sealed=sealed or clip_id in sealed_only,
                notes=notes,
            )
        )
    clips.sort(key=lambda clip: clip.index)
    return clips


def _clip_sort_key(meta_by_id: dict[str, dict]):
    def key(clip_id: str):
        record = meta_by_id.get(clip_id, {})
        return (record.get("index", 10**9), record.get("started_at") or "", clip_id)

    return key


def _load_motion(trip_dir: Path, warnings: list[str]) -> list[MotionSample]:
    path = trip_dir / "motion.jsonl"
    if not path.is_file():
        return []
    samples: list[MotionSample] = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
            samples.append(
                MotionSample(
                    at=parse_time(str(record["at"])),
                    ax=_optional_float(record.get("ax")),
                    ay=_optional_float(record.get("ay")),
                    az=_optional_float(record.get("az")),
                    gx=_optional_float(record.get("gx")),
                    gy=_optional_float(record.get("gy")),
                    gz=_optional_float(record.get("gz")),
                )
            )
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            warnings.append(f"skipped motion.jsonl line {line_no}")
    samples.sort(key=lambda sample: sample.at)
    return samples


def _read_maybe_sealed(
    path: Path,
    archive_key: bytes | None,
    storage_key: bytes | None,
    scratch: Path,
    warnings: list[str],
) -> bytes | None:
    if path.suffix != ".sealed":
        return path.read_bytes()
    opened = _open_sealed_file(path, archive_key, storage_key, scratch, warnings, suffix=".json")
    if opened is None:
        return None
    return opened.read_bytes()


def _open_sealed_file(
    path: Path,
    archive_key: bytes | None,
    storage_key: bytes | None,
    scratch: Path,
    warnings: list[str],
    suffix: str,
) -> Path | None:
    blob = path.read_bytes()
    if blob.startswith(b"SKYS") and storage_key is None:
        warnings.append(f"{path.name} is wrapped by the home server; supply the storage key")
        return None
    if archive_key is None:
        warnings.append(f"{path.name} is sealed; supply the archive key to decrypt it locally")
        return None
    try:
        plaintext = open_stored(blob, archive_key, storage_key)
    except SealError as exc:
        warnings.append(f"could not open {path.name}: {exc}")
        return None
    out = scratch / f"{path.stem}{suffix}"
    out.write_bytes(plaintext)
    return out


def _optional_float(value) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _optional_int(value) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _optional_time(value):
    if not value:
        return None
    return parse_time(str(value))


def new_id() -> str:
    return str(uuid.uuid4())


_TRIP_KEYS = {
    "tripId": "trip_id",
    "deviceId": "device_id",
    "startedAt": "started_at",
    "endedAt": "ended_at",
    "startReason": "start_reason",
    "endReason": "end_reason",
    "distanceM": "distance_m",
    "clipCount": "clip_count",
    "videoGapCount": "video_gap_count",
    "uploadState": "upload_state",
    "requiredDestinations": "required_destinations",
}
_POINT_KEYS = {
    "speedMps": "speed_mps",
    "courseDeg": "course_deg",
    "hAccuracyM": "h_accuracy_m",
    "altitudeM": "altitude_m",
    "peakAccelG": "peak_accel_g",
    "peakRotationDps": "peak_rotation_dps",
}
_EVENT_KEYS = {
    "eventId": "event_id",
    "tripId": "trip_id",
    "clipId": "clip_id",
}
_CLIP_KEYS = {
    "clipId": "clip_id",
    "tripId": "trip_id",
    "startedAt": "started_at",
    "endedAt": "ended_at",
    "durationMs": "duration_ms",
    "hasAudio": "has_audio",
    "lockReason": "lock_reason",
    "byteSize": "byte_size",
    "wrappedContentKey": "wrapped_content_key",
    "localPath": "local_path",
    "uploadState": "upload_state",
    "deletedAt": "deleted_at",
}


def _rename(record: dict, mapping: dict[str, str]) -> dict:
    out = dict(record)
    for src, dest in mapping.items():
        if dest not in out and src in out:
            out[dest] = out[src]
    return out


def _normalize_trip(record: dict) -> dict:
    trip = _rename(record, _TRIP_KEYS)
    if isinstance(trip.get("clips"), list):
        trip["clips"] = [_normalize_clip(item) if isinstance(item, dict) else item for item in trip["clips"]]
    if isinstance(trip.get("events"), list):
        trip["events"] = [_normalize_event(item) if isinstance(item, dict) else item for item in trip["events"]]
    return trip


def _normalize_point(record: dict) -> dict:
    return _rename(record, _POINT_KEYS)


def _normalize_event(record: dict) -> dict:
    return _rename(record, _EVENT_KEYS)


def _normalize_clip(record: dict) -> dict:
    clip = _rename(record, _CLIP_KEYS)
    if not clip.get("clip_id") and clip.get("object_id"):
        clip["clip_id"] = clip["object_id"]
    return clip


def _looks_like_track_file(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8").lstrip()
    except OSError:
        return False
    if text.startswith("["):
        return True
    if not text.startswith("{"):
        return "lat" in text
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return False
    if isinstance(obj.get("points"), list):
        return True
    return "lat" in obj and "lon" in obj


def _json_objects(text: str, warnings: list[str]) -> list[dict]:
    """Read JSONL, including pretty-printed objects written by the phone."""
    decoder = json.JSONDecoder()
    records: list[dict] = []
    index = 0
    length = len(text)
    while index < length:
        while index < length and text[index].isspace():
            index += 1
        if index >= length:
            break
        try:
            obj, end = decoder.raw_decode(text, index)
        except json.JSONDecodeError:
            warnings.append("skipped unreadable event text")
            break
        if isinstance(obj, dict):
            records.append(obj)
        elif isinstance(obj, list):
            records.extend(item for item in obj if isinstance(item, dict))
        index = end
    return records
