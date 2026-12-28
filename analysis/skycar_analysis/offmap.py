"""Offline addresses, roads, speed limits, and signs from an OpenStreetMap extract.

The lookup is a local SQLite file, so no coordinate leaves the machine. Building
the file needs ``pip install osmium``. Reading it uses the standard library.

    python3 -m skycar_analysis.offmap extract.osm.pbf offmap.sqlite

Map data is (c) OpenStreetMap contributors, under the ODbL.
"""

from __future__ import annotations

import math
import os
import sqlite3
import sys
from pathlib import Path

ADDRESS_RADIUS_M = 60.0
ROAD_RADIUS_M = 30.0
CONTROL_RADIUS_M = 30.0
CITY_RADIUS_M = 800.0
_M_PER_DEG = 111_320.0
_DRIVABLE = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified",
    "residential", "service", "living_street", "motorway_link", "trunk_link",
    "primary_link", "secondary_link", "tertiary_link",
}
_SCHEMA = """
CREATE VIRTUAL TABLE address USING rtree(id, a0, a1, o0, o1, +lat, +lon, +street, +city);
CREATE VIRTUAL TABLE road USING rtree(id, a0, a1, o0, o1,
    +lat0, +lon0, +lat1, +lon1, +name, +mph);
CREATE VIRTUAL TABLE control USING rtree(id, a0, a1, o0, o1, +lat, +lon, +kind);
"""


class OfflineMap:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)

    def close(self) -> None:
        self.db.close()

    def address(self, lat: float, lon: float) -> str | None:
        """Nearest street address, else the road name, else None."""
        hit = self._nearest("address", "lat, lon, street, city", lat, lon, ADDRESS_RADIUS_M)
        if hit:
            _, _, street, city = hit
            city = city or self._city(lat, lon)
            return f"{street}, {city}" if city else street
        road = self.road(lat, lon)
        if not road or not road["name"]:
            return None
        city = self._city(lat, lon)
        return f"{road['name']}, {city}" if city else road["name"]

    def road(self, lat: float, lon: float, course_deg: float | None = None) -> dict | None:
        """Road under a fix. A course keeps cross streets and overpasses from winning."""
        best = None
        for lat0, lon0, lat1, lon1, name, mph in self._around(
            "road", "lat0, lon0, lat1, lon1, name, mph", lat, lon, ROAD_RADIUS_M
        ):
            distance, bearing = _segment(lat, lon, lat0, lon0, lat1, lon1)
            if distance > ROAD_RADIUS_M:
                continue
            score = distance
            if course_deg is not None:
                off = abs((course_deg - bearing + 90.0) % 180.0 - 90.0)
                if off > 35.0:
                    score += ROAD_RADIUS_M
            if best is None or score < best[0]:
                best = (score, name, mph)
        return None if best is None else {"name": best[1], "speed_limit_mph": best[2]}

    def control(self, lat: float, lon: float) -> str | None:
        """``stop`` or ``traffic_signals`` when one is close."""
        hit = self._nearest("control", "lat, lon, kind", lat, lon, CONTROL_RADIUS_M)
        return hit[2] if hit else None

    def _city(self, lat: float, lon: float) -> str | None:
        for radius in (ADDRESS_RADIUS_M * 2, CITY_RADIUS_M):
            hit = self._nearest("address", "lat, lon, city", lat, lon, radius, "AND city IS NOT NULL")
            if hit:
                return hit[2]
        return None

    def _around(self, table: str, columns: str, lat: float, lon: float, radius: float, extra: str = ""):
        dlat = radius / _M_PER_DEG
        dlon = dlat / max(math.cos(math.radians(lat)), 0.01)
        return self.db.execute(
            f"SELECT {columns} FROM {table} WHERE a1>=? AND a0<=? AND o1>=? AND o0<=? {extra}",
            (lat - dlat, lat + dlat, lon - dlon, lon + dlon),
        )

    def _nearest(self, table, columns, lat, lon, radius, extra=""):
        best = None
        for row in self._around(table, columns, lat, lon, radius, extra):
            distance = _segment(lat, lon, row[0], row[1], row[0], row[1])[0]
            if distance <= radius and (best is None or distance < best[0]):
                best = (distance, row)
        return None if best is None else best[1]


def _segment(lat, lon, lat0, lon0, lat1, lon1) -> tuple[float, float]:
    """Distance in meters from a point to a segment, and the segment bearing."""
    kx = _M_PER_DEG * math.cos(math.radians(lat))
    x0, y0 = (lon0 - lon) * kx, (lat0 - lat) * _M_PER_DEG
    dx, dy = (lon1 - lon0) * kx, (lat1 - lat0) * _M_PER_DEG
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, -(x0 * dx + y0 * dy) / length))
    return math.hypot(x0 + t * dx, y0 + t * dy), math.degrees(math.atan2(dx, dy)) % 360.0


def parse_mph(value: str | None) -> int | None:
    """OSM ``maxspeed``. A bare number is km/h."""
    if not value:
        return None
    parts = value.split(";")[0].split()
    try:
        number = float(parts[0])
    except (ValueError, IndexError):
        return None
    if len(parts) > 1 and parts[1] == "mph":
        return round(number)
    return round(number * 0.621371)


class MapWriter:
    """Fill a new map file. Used by the builder and by tests."""

    def __init__(self, path: Path):
        Path(path).unlink(missing_ok=True)
        self.db = sqlite3.connect(path)
        self.db.executescript(_SCHEMA)
        self.ids = {"address": 0, "road": 0, "control": 0}

    def address(self, lat, lon, street, city=None):
        self._add("address", (lat, lat, lon, lon), (lat, lon, street, city))

    def road(self, lat0, lon0, lat1, lon1, name, mph=None):
        box = (min(lat0, lat1), max(lat0, lat1), min(lon0, lon1), max(lon0, lon1))
        self._add("road", box, (lat0, lon0, lat1, lon1, name, mph))

    def control(self, lat, lon, kind):
        self._add("control", (lat, lat, lon, lon), (lat, lon, kind))

    def _add(self, table, box, values):
        self.ids[table] += 1
        row = (self.ids[table], *box, *values)
        self.db.execute(f"INSERT INTO {table} VALUES ({','.join('?' * len(row))})", row)

    def close(self):
        self.db.commit()
        self.db.close()


def build(extract: Path, output: Path) -> dict:
    import osmium

    partial = Path(f"{output}.partial")
    writer = MapWriter(partial)
    for item in osmium.FileProcessor(str(extract)).with_locations():
        if not (item.is_node() or item.is_way()):
            continue
        tags = item.tags
        if item.is_node():
            points = [(item.location.lat, item.location.lon)]
            if tags.get("highway") in {"stop", "traffic_signals"}:
                writer.control(*points[0], tags["highway"])
        else:
            points = [(n.lat, n.lon) for n in item.nodes if n.location.valid()]
        if not points:
            continue
        number = tags.get("addr:housenumber")
        street = tags.get("addr:street")
        if number and street:
            # A building outline becomes its middle point.
            lat = sum(p[0] for p in points) / len(points)
            lon = sum(p[1] for p in points) / len(points)
            writer.address(lat, lon, f"{number} {street}", tags.get("addr:city"))
        if item.is_way() and tags.get("highway") in _DRIVABLE:
            name = tags.get("name") or tags.get("ref")
            mph = parse_mph(tags.get("maxspeed"))
            for (lat0, lon0), (lat1, lon1) in zip(points, points[1:]):
                writer.road(lat0, lon0, lat1, lon1, name, mph)
    writer.close()
    os.replace(partial, output)
    return writer.ids


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python3 -m skycar_analysis.offmap EXTRACT.osm.pbf OUTPUT.sqlite")
    print(build(Path(sys.argv[1]), Path(sys.argv[2])))
