import { readdir, readFile } from "node:fs/promises";
import path from "node:path";

import { isThumbName, isTripId } from "./paths";
import { loadPlaces, namePlace } from "./places";
import type {
  AnalysisIndex,
  AnalysisSource,
  TrackSample,
  TripDetail,
  TripEvent,
  TripMetrics,
  TripSummary,
} from "./types";

export function analysisSource(): AnalysisSource {
  const root = process.env.SKYCAR_ANALYSIS_DIR?.trim();
  if (root) return { kind: "filesystem", root: path.resolve(root) };
  const baseUrl = process.env.SKYCAR_ANALYSIS_API_URL?.trim();
  if (baseUrl) {
    return {
      kind: "remote",
      baseUrl: baseUrl.replace(/\/$/, ""),
      token: process.env.SKYCAR_ANALYSIS_API_TOKEN?.trim() ?? "",
    };
  }
  return { kind: "unconfigured" };
}

export async function loadIndex(): Promise<AnalysisIndex | null> {
  const source = analysisSource();
  if (source.kind === "unconfigured") return null;
  if (source.kind === "remote") return remoteJson<AnalysisIndex>(source, "/api/index");
  const index = await readJson<AnalysisIndex>(path.join(source.root, "index.json"));
  if (!index) return null;
  const places = await loadPlaces();
  // index.json has no endpoints, so they come from each trip's metrics.
  const trips = await Promise.all(
    index.trips.map(async (trip) => {
      const tripDir = await resolveTripDir(source.root, trip.trip_id);
      const metrics = tripDir
        ? await readJson<TripMetrics>(path.join(tripDir, "metrics.json"))
        : null;
      return {
        ...trip,
        start: namePlace(metrics?.start, places),
        end: namePlace(metrics?.end, places),
      };
    }),
  );
  return { ...index, trips };
}

export async function loadTrip(tripId: string): Promise<TripDetail | null> {
  if (!isTripId(tripId)) return null;
  const source = analysisSource();
  if (source.kind === "unconfigured") return null;
  if (source.kind === "remote") return remoteJson<TripDetail>(source, `/api/trips/${tripId}`);
  const tripDir = await resolveTripDir(source.root, tripId);
  if (!tripDir) return null;
  const summary = await readJson<TripSummary>(path.join(tripDir, "summary.json"));
  const metrics = await readJson<TripMetrics>(path.join(tripDir, "metrics.json"));
  const events = await readJson<TripEvent[]>(path.join(tripDir, "events.json"));
  const samples = await readJson<TrackSample[]>(path.join(tripDir, "samples.json"));
  if (!summary || !metrics || !events || !samples) return null;
  const places = await loadPlaces();
  const named = {
    ...metrics,
    start: namePlace(metrics.start, places),
    end: namePlace(metrics.end, places),
  };
  return { summary, metrics: named, events, samples };
}

export async function loadThumb(tripId: string, name: string): Promise<Buffer | null> {
  if (!isTripId(tripId) || !isThumbName(name)) return null;
  const source = analysisSource();
  if (source.kind === "remote") {
    const headers: HeadersInit = {};
    if (source.token) headers.Authorization = `Bearer ${source.token}`;
    const response = await fetch(`${source.baseUrl}/api/trips/${tripId}/thumbs/${name}`, {
      headers,
      cache: "no-store",
    });
    if (!response.ok) return null;
    return Buffer.from(await response.arrayBuffer());
  }
  if (source.kind !== "filesystem") return null;
  const tripDir = await resolveTripDir(source.root, tripId);
  if (!tripDir) return null;
  const thumbsDir = path.join(tripDir, "thumbs");
  const fileName = await resolveName(thumbsDir, name);
  if (!fileName) return null;
  const resolved = path.resolve(thumbsDir, fileName);
  const root = path.resolve(thumbsDir);
  if (!resolved.startsWith(root + path.sep)) return null;
  try {
    return await readFile(resolved);
  } catch {
    return null;
  }
}

async function resolveTripDir(root: string, tripId: string): Promise<string | null> {
  const tripsDir = path.join(root, "trips");
  const name = await resolveName(tripsDir, tripId);
  return name ? path.join(tripsDir, name) : null;
}

async function resolveName(dir: string, wanted: string): Promise<string | null> {
  try {
    const names = await readdir(dir);
    return names.find((name) => name.toLowerCase() === wanted.toLowerCase()) ?? null;
  } catch {
    return null;
  }
}

async function readJson<T>(file: string): Promise<T | null> {
  try {
    return JSON.parse(await readFile(file, "utf8")) as T;
  } catch {
    return null;
  }
}

async function remoteJson<T>(
  source: Extract<AnalysisSource, { kind: "remote" }>,
  pathname: string,
): Promise<T | null> {
  const headers: HeadersInit = { Accept: "application/json" };
  if (source.token) headers.Authorization = `Bearer ${source.token}`;
  const response = await fetch(`${source.baseUrl}${pathname}`, {
    headers,
    cache: "no-store",
  });
  if (!response.ok) return null;
  return (await response.json()) as T;
}
