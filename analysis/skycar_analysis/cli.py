"""Command line for local driving analysis."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .analyze import analyze_trip
from .crypto import SealError, load_archive_key, load_storage_key
from .device import select_device
from .home import analyze_ready, init_local, load_home_config, open_review, start, status
from .ingest import discover_trips, load_trip
from .report import write_index, write_trip
from .synth import write_synthetic_trip


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="skycar-analysis",
        description="Analyze Skycar trips on this machine. Footage is not uploaded.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    analyze = sub.add_parser("analyze", help="Ingest trips and write a review folder")
    analyze.add_argument("root", type=Path, help="Phone archive, home-server root, or one trip folder")
    analyze.add_argument("-o", "--output", type=Path, required=True, help="Private output folder")
    analyze.add_argument("--archive-key", type=Path, help="Local file with the archive key")
    analyze.add_argument("--storage-key", type=Path, help="Local home-server storage key, if objects are wrapped")
    analyze.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda", "mps"])
    analyze.add_argument("--map", type=Path, help="Offline map file built by skycar_analysis.offmap")
    analyze.add_argument("--frames", type=int, default=6, help="Frames sampled from each clip")

    show = sub.add_parser("show", help="Print the summary for one analyzed trip")
    show.add_argument("output", type=Path)
    show.add_argument("--trip", help="Trip id. Defaults to the first trip in the index.")

    serve = sub.add_parser("serve", help="Serve the review pages on localhost only")
    serve.add_argument("output", type=Path)
    serve.add_argument("--port", type=int, default=8765)

    fixture = sub.add_parser("fixture", help="Write a synthetic trip for a local trial")
    fixture.add_argument("root", type=Path)
    fixture.add_argument("--sealed", action="store_true")
    fixture.add_argument("--archive-key", type=Path)

    device = sub.add_parser("device", help="Show whether a GPU is visible")
    device.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda", "mps"])

    home = sub.add_parser("home", help="Watch home-server trip storage and manage analysis")
    home_sub = home.add_subparsers(dest="home_command", required=True)
    home_init = home_sub.add_parser("init", help="Write a local analysis config")
    home_init.add_argument("--dir", type=Path, default=Path("analysis/local"))
    for name, help_text in (
        ("start", "Watch storage and serve the private review on localhost"),
        ("once", "Analyze ready trips once"),
        ("status", "Show watcher and trip status"),
        ("open", "Print the private review file"),
    ):
        cmd = home_sub.add_parser(name, help=help_text)
        cmd.add_argument("--config", type=Path, default=Path("analysis/local/config.toml"))
    rerun = home_sub.add_parser("rerun", help="Analyze one trip again")
    rerun.add_argument("trip_id")
    rerun.add_argument("--config", type=Path, default=Path("analysis/local/config.toml"))

    args = parser.parse_args(argv)
    if args.command == "analyze":
        return _analyze(args)
    if args.command == "show":
        return _show(args)
    if args.command == "serve":
        return _serve(args)
    if args.command == "fixture":
        return _fixture(args)
    if args.command == "device":
        chosen = select_device(args.device)
        print(json.dumps({"name": chosen.name, "backend": chosen.backend, "detail": chosen.detail}))
        return 0
    if args.command == "home":
        return _home(args)
    return 2


def _analyze(args: argparse.Namespace) -> int:
    key = None
    storage_key = None
    if args.archive_key or _needs_key_hint(args.root):
        try:
            key = load_archive_key(str(args.archive_key) if args.archive_key else None)
        except Exception as exc:
            if args.archive_key:
                print(str(exc), file=sys.stderr)
                return 2
    if args.storage_key:
        try:
            storage_key = load_storage_key(str(args.storage_key))
        except Exception as exc:
            print(str(exc), file=sys.stderr)
            return 2
    elif os_storage_key_present():
        storage_key = load_storage_key(None)
    trips = discover_trips(args.root)
    if not trips:
        print(f"no trip.json found under {args.root}", file=sys.stderr)
        return 2
    args.output.mkdir(parents=True, exist_ok=True)
    summaries = []
    with tempfile.TemporaryDirectory(prefix="skycar-analysis-") as scratch:
        for trip_dir in trips:
            bundle = load_trip(trip_dir, archive_key=key, storage_key=storage_key, work_dir=Path(scratch))
            result = analyze_trip(bundle, args.output, device_prefer=args.device, frame_count=args.frames, map_path=args.map)
            write_trip(args.output, result)
            summaries.append(result["summary"])
            print(f"analyzed {bundle.trip_id}: {result['metrics'].get('distance_km')} km, {result['summary']['event_count']} events")
    write_index(args.output, summaries)
    print(f"review {args.output / 'index.html'}")
    return 0


def os_storage_key_present() -> bool:
    import os

    return bool(os.environ.get("SKYCAR_STORAGE_KEY"))


def _needs_key_hint(root: Path) -> bool:
    return any(root.rglob("*.sealed"))


def _show(args: argparse.Namespace) -> int:
    index_path = args.output / "index.json"
    if not index_path.is_file():
        print("run analyze first", file=sys.stderr)
        return 2
    index = json.loads(index_path.read_text(encoding="utf-8"))
    trip_id = args.trip or (index["trips"][0]["trip_id"] if index["trips"] else None)
    if not trip_id:
        print("no trips in index", file=sys.stderr)
        return 2
    summary = json.loads((args.output / "trips" / trip_id / "summary.json").read_text(encoding="utf-8"))
    print(json.dumps(summary, indent=2))
    return 0


def _serve(args: argparse.Namespace) -> int:
    directory = args.output.resolve()

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *handler_args, **handler_kwargs):
            super().__init__(*handler_args, directory=str(directory), **handler_kwargs)

        def log_message(self, format: str, *log_args) -> None:
            sys.stderr.write("local review: " + (format % log_args) + "\n")

    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"review http://127.0.0.1:{args.port}/index.html")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")
    return 0


def _home(args: argparse.Namespace) -> int:
    if args.home_command == "init":
        path = init_local(args.dir)
        print(path)
        print("place the archive key in the archive_key file named by that config")
        return 0
    try:
        cfg = load_home_config(args.config)
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        return 2
    try:
        if args.home_command == "start":
            return start(cfg)
        if args.home_command == "once":
            print(json.dumps(analyze_ready(cfg), indent=2))
            return 0
        if args.home_command == "rerun":
            print(json.dumps(analyze_ready(cfg, only=args.trip_id, force=True), indent=2))
            return 0
    except SealError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if args.home_command == "status":
        print(json.dumps(status(cfg), indent=2))
        return 0
    if args.home_command == "open":
        try:
            print(open_review(cfg))
        except FileNotFoundError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        return 0
    return 2


def _fixture(args: argparse.Namespace) -> int:
    key = None
    if args.sealed:
        key_path = args.archive_key
        if key_path is None:
            print("--sealed needs --archive-key", file=sys.stderr)
            return 2
        key = load_archive_key(str(key_path))
    trip = write_synthetic_trip(args.root, sealed=args.sealed, archive_key=key)
    print(trip)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
