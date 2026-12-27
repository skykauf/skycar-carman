"""Write JSON results and a local HTML review page."""

from __future__ import annotations

import html
import json
from pathlib import Path


def write_trip(output_dir: Path, result: dict) -> None:
    trip_dir = output_dir / "trips" / result["summary"]["trip_id"]
    trip_dir.mkdir(parents=True, exist_ok=True)
    _write_json(trip_dir / "summary.json", result["summary"])
    _write_json(trip_dir / "metrics.json", result["metrics"])
    _write_json(trip_dir / "events.json", result["events"])
    _write_json(trip_dir / "track.geojson", result["track"])
    _write_json(trip_dir / "samples.json", result["samples"])
    (trip_dir / "report.html").write_text(_trip_html(result), encoding="utf-8")


def write_index(output_dir: Path, summaries: list[dict]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    index = {
        "trip_count": len(summaries),
        "distance_km": round(sum(item["metrics"].get("distance_km") or 0 for item in summaries), 3),
        "duration_s": round(sum(item["metrics"].get("duration_s") or 0 for item in summaries), 1),
        "event_count": sum(item.get("event_count") or 0 for item in summaries),
        "trips": [
            {
                "trip_id": item["trip_id"],
                "started_at": item["metrics"].get("started_at"),
                "distance_km": item["metrics"].get("distance_km"),
                "duration_s": item["metrics"].get("duration_s"),
                "max_speed_mps": item["metrics"].get("max_speed_mps"),
                "event_count": item.get("event_count"),
                "report": f"trips/{item['trip_id']}/report.html",
            }
            for item in summaries
        ],
    }
    _write_json(output_dir / "index.json", index)
    (output_dir / "index.html").write_text(_index_html(index), encoding="utf-8")


def _write_json(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _index_html(index: dict) -> str:
    rows = []
    for trip in index["trips"]:
        rows.append(
            "<tr>"
            f"<td><a href=\"{html.escape(trip['report'])}\">{html.escape(trip['trip_id'])}</a></td>"
            f"<td>{html.escape(str(trip.get('started_at') or ''))}</td>"
            f"<td>{html.escape(str(trip.get('distance_km')))}</td>"
            f"<td>{html.escape(str(trip.get('duration_s')))}</td>"
            f"<td>{html.escape(str(trip.get('max_speed_mps')))}</td>"
            f"<td>{html.escape(str(trip.get('event_count')))}</td>"
            "</tr>"
        )
    body = "\n".join(rows) or "<tr><td colspan=\"6\">No trips</td></tr>"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Skycar driving analysis</title>
  <style>{_CSS}</style>
</head>
<body>
  <h1>Skycar driving analysis</h1>
  <p>{index['trip_count']} trips, {index['distance_km']} km, {index['event_count']} events.
     Results stay on this machine.</p>
  <table>
    <thead><tr><th>Trip</th><th>Started</th><th>km</th><th>Seconds</th><th>Max m/s</th><th>Events</th></tr></thead>
    <tbody>
      {body}
    </tbody>
  </table>
</body>
</html>
"""


def _trip_html(result: dict) -> str:
    summary = result["summary"]
    metrics = result["metrics"]
    events = result["events"]
    samples = result["samples"]
    metric_rows = "".join(
        f"<tr><th>{html.escape(key)}</th><td>{html.escape(_show(value))}</td></tr>"
        for key, value in metrics.items()
        if key not in {"speed_histogram_mps", "light", "motion", "bounds", "start", "end"}
    )
    event_rows = "".join(
        "<tr>"
        f"<td>{html.escape(event.get('at') or '')}</td>"
        f"<td>{html.escape(event.get('kind') or '')}</td>"
        f"<td>{html.escape(event.get('source') or '')}</td>"
        f"<td>{html.escape(event.get('severity') or '')}</td>"
        f"<td>{html.escape(event.get('detail') or '')}</td>"
        f"<td>{html.escape(event.get('meaning') or '')}</td>"
        "</tr>"
        for event in events
    )
    polyline = _svg(samples)
    limits = "".join(f"<li>{html.escape(item)}</li>" for item in summary.get("limits", []))
    warnings = "".join(f"<li>{html.escape(item)}</li>" for item in summary.get("warnings", []))
    thumbs = _thumbs(summary["trip_id"], summary.get("vision", {}).get("clips", []))
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Trip {html.escape(summary['trip_id'])}</title>
  <style>{_CSS}</style>
</head>
<body>
  <p><a href="../../index.html">All trips</a></p>
  <h1>Trip {html.escape(summary['trip_id'])}</h1>
  <p>Compute: {html.escape(summary['device']['backend'])} ({html.escape(summary['device']['detail'])}).
     Layout: {html.escape(summary.get('layout') or '')}.</p>
  <h2>Track</h2>
  {polyline}
  <h2>Metrics</h2>
  <table>{metric_rows}</table>
  <h2>Events</h2>
  <table>
    <thead><tr><th>Time</th><th>Kind</th><th>Source</th><th>Severity</th><th>Detail</th><th>Meaning</th></tr></thead>
    <tbody>{event_rows or '<tr><td colspan="6">None</td></tr>'}</tbody>
  </table>
  <h2>Sampled frames</h2>
  <div class="thumbs">{thumbs or '<p>No frames sampled.</p>'}</div>
  <h2>Warnings</h2>
  <ul>{warnings or '<li>None</li>'}</ul>
  <h2>What this setup cannot know</h2>
  <ul>{limits}</ul>
</body>
</html>
"""


def _thumbs(trip_id: str, clips: list[dict]) -> str:
    # Thumbnails live in the analysis output root, not inside the trip folder.
    bits = []
    for clip in clips:
        clip_id = clip.get("clip_id")
        sampled = int(clip.get("sampled") or 0)
        for index in range(sampled):
            src = f"../../trips/{html.escape(trip_id)}/thumbs/{html.escape(str(clip_id))}-{index}.png"
            # analyze writes thumbs under the trip output dir
            src = f"thumbs/{html.escape(str(clip_id))}-{index}.png"
            bits.append(f'<img src="{src}" alt="clip {html.escape(str(clip_id))} frame {index}">')
    return "".join(bits)


def _svg(samples: list[dict]) -> str:
    if len(samples) < 2:
        return "<p>No track to draw.</p>"
    lats = [sample["lat"] for sample in samples]
    lons = [sample["lon"] for sample in samples]
    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)
    span_lat = max(max_lat - min_lat, 1e-6)
    span_lon = max(max_lon - min_lon, 1e-6)
    points = []
    for sample in samples:
        x = 20 + 560 * (sample["lon"] - min_lon) / span_lon
        y = 180 - 160 * (sample["lat"] - min_lat) / span_lat
        points.append(f"{x:.1f},{y:.1f}")
    speeds = [sample["speed_mps"] for sample in samples]
    peak = max(speeds) or 1.0
    bars = []
    width = 560 / max(len(speeds) - 1, 1)
    for index, speed in enumerate(speeds):
        height = 70 * speed / peak
        bars.append(
            f'<rect x="{20 + index * width:.1f}" y="{280 - height:.1f}" width="{max(width - 0.4, 0.4):.1f}" height="{height:.1f}" fill="#245" />'
        )
    return (
        '<svg viewBox="0 0 600 300" width="100%" role="img" aria-label="Track and speed">'
        f'<polyline fill="none" stroke="#163" stroke-width="2" points="{" ".join(points)}" />'
        + "".join(bars)
        + '<text x="20" y="16" font-size="12">Track</text>'
        + '<text x="20" y="200" font-size="12">Speed</text>'
        + "</svg>"
    )


def _show(value) -> str:
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return "" if value is None else str(value)


_CSS = """
body { font-family: sans-serif; margin: 24px; color: #1b1b1b; max-width: 1100px; }
table { border-collapse: collapse; width: 100%; margin: 12px 0 24px; }
th, td { border-bottom: 1px solid #ddd; text-align: left; padding: 6px 8px; vertical-align: top; }
th { width: 28%; }
td:first-child, th:first-child { white-space: nowrap; }
.thumbs img { width: 160px; height: 90px; margin: 4px; background: #111; }
a { color: #164; }
"""
