"""Watch private home-server trip storage and analyze trips as they land."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import tempfile
import threading
import time
import tomllib
from dataclasses import dataclass
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .analyze import analyze_trip
from .crypto import SealError, load_key_file
from .device import select_device
from .ingest import discover_trips, load_trip
from .report import write_index, write_trip

DEFAULT_CONFIG = Path("analysis/local/config.toml")


@dataclass
class HomeConfig:
    storage_root: Path
    output_dir: Path
    archive_key: Path
    storage_key: Path
    device: str = "auto"
    frames: int = 6
    offline_map: Path = Path("analysis/local/offmap.sqlite")
    poll_seconds: float = 5
    review_host: str = "127.0.0.1"
    review_port: int = 8765
    config_path: Path = DEFAULT_CONFIG


def init_local(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    config_path = directory / "config.toml"
    if not config_path.exists():
        config_path.write_text(
            "\n".join(
                [
                    "# Local analysis config. Do not commit this file.",
                    'storage_root = "server/local/data"',
                    f'output_dir = "{(directory / "out").resolve()}"',
                    f'archive_key = "{(directory / "archive.key").resolve()}"',
                    'storage_key = "server/local/storage.key"',
                    'device = "auto"',
                    "frames = 6",
                    "poll_seconds = 5",
                    'review_host = "127.0.0.1"',
                    "review_port = 8765",
                    "",
                ]
            ),
            encoding="utf-8",
        )
    (directory / "out").mkdir(exist_ok=True)
    return config_path


def load_home_config(path: Path | None = None) -> HomeConfig:
    config_path = Path(path or os.environ.get("SKYCAR_ANALYSIS_CONFIG") or DEFAULT_CONFIG)
    if not config_path.is_file():
        raise FileNotFoundError(f"analysis config not found: {config_path}")
    with config_path.open("rb") as fh:
        data = tomllib.load(fh)
    base = config_path.parent

    def resolve(value: str) -> Path:
        candidate = Path(value)
        if candidate.is_absolute():
            return candidate
        # Relative paths are from the directory where the owner runs the command.
        return (Path.cwd() / candidate).resolve()

    return HomeConfig(
        storage_root=resolve(str(data.get("storage_root", "server/local/data"))),
        output_dir=resolve(str(data.get("output_dir", "analysis/local/out"))),
        archive_key=resolve(str(data.get("archive_key", "analysis/local/archive.key"))),
        storage_key=resolve(str(data.get("storage_key", "server/local/storage.key"))),
        device=str(data.get("device", "auto")),
        frames=int(data.get("frames", 6)),
        offline_map=resolve(str(data.get("offline_map", "analysis/local/offmap.sqlite"))),
        poll_seconds=float(data.get("poll_seconds", 5)),
        review_host=str(data.get("review_host", "127.0.0.1")),
        review_port=int(data.get("review_port", 8765)),
        config_path=config_path.resolve(),
    )


def trip_ready(trip_dir: Path) -> tuple[bool, str]:
    """A trip is ready when the manifest's objects are on disk, or an ended trip has settled files."""
    manifest_path = trip_dir / "manifest.json"
    if manifest_path.is_file():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return False, "manifest is unreadable"
        missing = _missing_objects(trip_dir, manifest)
        if missing:
            return False, "waiting for " + ", ".join(missing[:4])
        return True, "manifest complete"
    trip_path = trip_dir / "trip.json"
    if not trip_path.is_file():
        return False, "no trip.json"
    try:
        trip = json.loads(trip_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False, "trip.json is unreadable"
    ended = trip.get("ended_at") or trip.get("endedAt")
    if not ended:
        return False, "trip still open"
    sealed = list(trip_dir.rglob("*.sealed"))
    if not sealed and not (trip_dir / "tracks").exists():
        return False, "no track or clips yet"
    return True, "ended trip"


def fingerprint(trip_dir: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(trip_dir.rglob("*")):
        if not path.is_file():
            continue
        stat = path.stat()
        digest.update(str(path.relative_to(trip_dir)).encode())
        digest.update(str(stat.st_size).encode())
        digest.update(str(int(stat.st_mtime)).encode())
    return digest.hexdigest()


def analyze_ready(cfg: HomeConfig, *, only: str | None = None, force: bool = False) -> list[dict]:
    archive = _read_key(cfg.archive_key, "archive key")
    storage = _read_key(cfg.storage_key, "storage key") if cfg.storage_key.is_file() else None
    state = _load_state(cfg)
    results = []
    trips = discover_trips(cfg.storage_root) if cfg.storage_root.exists() else []
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="skycar-home-") as scratch:
        for trip_dir in trips:
            trip_id = trip_dir.name
            if only and trip_id.lower() != only.lower():
                continue
            ready, reason = trip_ready(trip_dir)
            mark = fingerprint(trip_dir)
            previous = state["trips"].get(trip_id, {})
            if not ready:
                state["trips"][trip_id] = {"status": "waiting", "detail": reason, "fingerprint": mark}
                results.append({"trip_id": trip_id, "status": "waiting", "detail": reason})
                continue
            if not force and previous.get("status") == "analyzed" and previous.get("fingerprint") == mark:
                results.append({"trip_id": trip_id, "status": "analyzed", "detail": "unchanged"})
                continue
            try:
                bundle = load_trip(trip_dir, archive_key=archive, storage_key=storage, work_dir=Path(scratch))
                result = analyze_trip(bundle, cfg.output_dir, device_prefer=cfg.device, frame_count=cfg.frames, map_path=cfg.offline_map)
                write_trip(cfg.output_dir, result)
                state["trips"][trip_id] = {
                    "status": "analyzed",
                    "detail": reason,
                    "fingerprint": mark,
                    "event_count": result["summary"]["event_count"],
                    "distance_km": result["metrics"].get("distance_km"),
                }
                results.append({"trip_id": trip_id, "status": "analyzed", "detail": reason})
            except Exception as exc:
                state["trips"][trip_id] = {"status": "failed", "detail": str(exc), "fingerprint": mark}
                results.append({"trip_id": trip_id, "status": "failed", "detail": str(exc)})
    _rebuild_index(cfg)
    device = select_device(cfg.device)
    state["device"] = {"backend": device.backend, "detail": device.detail}
    state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    _save_state(cfg, state)
    return results


def status(cfg: HomeConfig) -> dict:
    state = _load_state(cfg)
    device = select_device(cfg.device)
    trips = state.get("trips", {})
    counts = {"waiting": 0, "analyzed": 0, "failed": 0}
    for item in trips.values():
        counts[item.get("status", "waiting")] = counts.get(item.get("status", "waiting"), 0) + 1
    pid = _read_pid(cfg)
    return {
        "running": _pid_alive(pid),
        "pid": pid,
        "device": {"backend": device.backend, "detail": device.detail},
        "storage_root": str(cfg.storage_root),
        "output_dir": str(cfg.output_dir),
        "review": f"http://{cfg.review_host}:{cfg.review_port}/index.html",
        "review_file": str(cfg.output_dir / "index.html"),
        "counts": counts,
        "trips": trips,
    }


def start(cfg: HomeConfig) -> int:
    if cfg.review_host not in {"127.0.0.1", "::1", "localhost"}:
        raise SystemExit("review_host must stay on localhost")
    _read_key(cfg.archive_key, "archive key")
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    _write_pid(cfg)
    stop = threading.Event()

    def handle(signum, frame):
        stop.set()

    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGINT, handle)
    server = _start_review(cfg)
    print(f"watching {cfg.storage_root}", flush=True)
    print(f"review http://{cfg.review_host}:{cfg.review_port}/index.html", flush=True)
    try:
        while not stop.is_set():
            for item in analyze_ready(cfg):
                if item["status"] != "analyzed" or item["detail"] != "unchanged":
                    print(f"{item['trip_id']}: {item['status']} ({item['detail']})", flush=True)
            stop.wait(cfg.poll_seconds)
    finally:
        server.shutdown()
        _clear_pid(cfg)
    return 0


def open_review(cfg: HomeConfig) -> str:
    path = cfg.output_dir / "index.html"
    if not path.is_file():
        raise FileNotFoundError("no review output yet")
    return str(path)


def _sealed_exists(directory: Path, object_id: str) -> bool:
    if not directory.is_dir():
        return False
    wanted = object_id.lower()
    for path in directory.iterdir():
        if path.is_file() and path.suffix == ".sealed" and path.stem.lower() == wanted:
            return True
    return False


def _missing_objects(trip_dir: Path, manifest: dict) -> list[str]:
    missing = []
    for item in manifest.get("clips") or []:
        object_id = str(item.get("id") or item.get("clip_id") or "")
        if object_id and not _sealed_exists(trip_dir / "clips", object_id):
            missing.append(object_id)
    for item in manifest.get("track_chunks") or []:
        object_id = str(item.get("id") or item.get("chunk_id") or "")
        if object_id and not _sealed_exists(trip_dir / "tracks", object_id):
            missing.append(object_id)
    return missing


def _read_key(path: Path, label: str) -> bytes:
    if not path.is_file():
        raise SealError(f"{label} file is missing")
    return load_key_file(str(path), "", label)


def _state_path(cfg: HomeConfig) -> Path:
    return cfg.output_dir / "state.json"


def _load_state(cfg: HomeConfig) -> dict:
    path = _state_path(cfg)
    if not path.is_file():
        return {"trips": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"trips": {}}
    data.setdefault("trips", {})
    return data


def _save_state(cfg: HomeConfig, state: dict) -> None:
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    _state_path(cfg).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")


def _rebuild_index(cfg: HomeConfig) -> None:
    summaries = []
    trips_dir = cfg.output_dir / "trips"
    if trips_dir.is_dir():
        for summary_path in sorted(trips_dir.glob("*/summary.json")):
            summaries.append(json.loads(summary_path.read_text(encoding="utf-8")))
    write_index(cfg.output_dir, summaries)


def _pid_path(cfg: HomeConfig) -> Path:
    return cfg.output_dir / "watcher.pid"


def _write_pid(cfg: HomeConfig) -> None:
    _pid_path(cfg).write_text(str(os.getpid()) + "\n", encoding="utf-8")


def _read_pid(cfg: HomeConfig) -> int | None:
    path = _pid_path(cfg)
    if not path.is_file():
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        return None


def _pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _clear_pid(cfg: HomeConfig) -> None:
    _pid_path(cfg).unlink(missing_ok=True)


def _start_review(cfg: HomeConfig) -> ThreadingHTTPServer:
    directory = str(cfg.output_dir.resolve())

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=directory, **kwargs)

        def log_message(self, format, *args):
            return

    server = ThreadingHTTPServer((cfg.review_host, cfg.review_port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server
