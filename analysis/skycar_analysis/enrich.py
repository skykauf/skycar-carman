"""Add map facts to analyzed samples, endpoints, and events."""

from __future__ import annotations

from .geo import format_time, parse_time
from .offmap import OfflineMap

OVER_LIMIT_MPH = 10
OVER_LIMIT_SECONDS = 5.0
MPS_TO_MPH = 2.23694
MAX_ACCURACY_M = 30.0
_CONTROL_WORDS = {"stop": "at a stop sign", "traffic_signals": "at a traffic signal"}


def enrich(offmap: OfflineMap, rows: list[dict], metrics: dict, events: list[dict]) -> None:
    """``rows`` are the sample dicts written to samples.json, in time order."""
    cache: dict[tuple[float, float], str | None] = {}

    def address(lat: float, lon: float) -> str | None:
        key = (round(lat, 4), round(lon, 4))  # about 11 m
        if key not in cache:
            cache[key] = offmap.address(lat, lon)
        return cache[key]

    for row in rows:
        row["address"] = address(row["lat"], row["lon"])
        moving = row["speed_mps"] > 2.0
        road = offmap.road(row["lat"], row["lon"], row["course_deg"] if moving else None)
        row["road"] = road["name"] if road else None
        row["speed_limit_mph"] = road["speed_limit_mph"] if road else None
    for key in ("start", "end"):
        if metrics.get(key):
            metrics[key]["address"] = address(metrics[key]["lat"], metrics[key]["lon"])
    events.extend(_over_limit(rows))
    for event in events:
        if event["kind"] == "stop" and "lat" in event:
            control = offmap.control(event["lat"], event["lon"])
            if control:
                event["detail"] += f", {_CONTROL_WORDS[control]}"
    events.sort(key=lambda event: event["at"])


def _over_limit(rows: list[dict]) -> list[dict]:
    events: list[dict] = []
    run: list[dict] = []

    def flush() -> None:
        if len(run) < 2:
            return
        seconds = (parse_time(run[-1]["at"]) - parse_time(run[0]["at"])).total_seconds()
        if seconds < OVER_LIMIT_SECONDS:
            return
        peak = max(run, key=lambda row: row["speed_mps"])
        events.append(
            {
                "at": format_time(parse_time(run[0]["at"])),
                "kind": "over_limit",
                "source": "map",
                "severity": "medium",
                "clip_id": None,
                "detail": f"{peak['speed_mps'] * MPS_TO_MPH:.0f} mph in a {peak['speed_limit_mph']} zone",
                "value": peak["speed_mps"],
                "duration_s": round(seconds, 1),
                "meaning": "GPS speed stayed well above the mapped limit. The map can be wrong or out of date.",
                "lat": peak["lat"],
                "lon": peak["lon"],
            }
        )

    for row in rows:
        limit = row.get("speed_limit_mph")
        accuracy = row.get("h_accuracy_m")
        over = (
            limit is not None
            and (accuracy is None or accuracy <= MAX_ACCURACY_M)
            and row["speed_mps"] * MPS_TO_MPH >= limit + OVER_LIMIT_MPH
        )
        gap = run and (parse_time(row["at"]) - parse_time(run[-1]["at"])).total_seconds() > 5.0
        if not over or gap:
            flush()
            run = []
        if over:
            run.append(row)
    flush()
    return events
