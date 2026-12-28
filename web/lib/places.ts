import { readFile } from "node:fs/promises";

import type { Endpoint } from "./types";

type Place = { name: string; lat: number; lon: number; radius_m: number };

const DEFAULT_RADIUS_M = 150;

/** Read the owner's private place names. A missing file means no names. */
export async function loadPlaces(): Promise<Place[]> {
  const file = process.env.SKYCAR_PLACES_FILE?.trim();
  if (!file) return [];
  let raw: unknown;
  try {
    raw = JSON.parse(await readFile(/* turbopackIgnore: true */ file, "utf8"));
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") {
      console.warn("SKYCAR_PLACES_FILE could not be read; places are unnamed");
    }
    return [];
  }
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item) => {
    if (typeof item?.name !== "string" || !Number.isFinite(item.lat) || !Number.isFinite(item.lon)) {
      return [];
    }
    const radius = Number.isFinite(item.radius_m) ? item.radius_m : DEFAULT_RADIUS_M;
    return [{ name: item.name, lat: item.lat, lon: item.lon, radius_m: radius }];
  });
}

export function namePlace(
  endpoint: Endpoint | null | undefined,
  places: Place[],
): Endpoint | null {
  if (!endpoint) return null;
  let best: { name: string; distance: number } | null = null;
  for (const place of places) {
    const distance = distanceM(endpoint, place);
    if (distance <= place.radius_m && (!best || distance < best.distance)) {
      best = { name: place.name, distance };
    }
  }
  return { ...endpoint, place: best?.name ?? null };
}

function distanceM(a: { lat: number; lon: number }, b: { lat: number; lon: number }): number {
  const rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad;
  const dLon = (b.lon - a.lon) * rad;
  const h =
    Math.sin(dLat / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371000 * Math.asin(Math.min(1, Math.sqrt(h)));
}
