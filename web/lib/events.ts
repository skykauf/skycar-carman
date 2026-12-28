import type { TrackSample, TripDetail, TripEvent, VisionClip } from "./types";

/** Farthest a GPS fix may be from an event and still stand in for its position. */
const MAX_FIX_GAP_MS = 10_000;

export type EventContext = {
  /** Event time, moved to the sampled frame for frame-model events. */
  at: string;
  /** Closest track sample, or null when the track has no fix near the event. */
  sample: TrackSample | null;
  position: { lat: number; lon: number } | null;
  clip: VisionClip | null;
  /** Sampled frame closest to the event. */
  frame: number | null;
};

export function eventContext(trip: TripDetail, event: TripEvent): EventContext {
  const clips = trip.summary.vision.clips;
  const eventMs = Date.parse(event.at);
  const clip = event.clip_id
    ? (clips.find((item) => item.clip_id.toLowerCase() === event.clip_id?.toLowerCase()) ?? null)
    : (clips.find((item) => clipContains(item, eventMs)) ?? null);

  // Analysis stamps a frame-model event with the clip start and names the frame in `detail`.
  const named = event.source === "vision_model" ? /^frame (\d+)/.exec(event.detail) : null;
  let frame: number | null = null;
  let atMs = eventMs;
  if (named && clip) {
    frame = Number(named[1]);
    atMs = eventMs + frameOffsetMs(clip, frame);
  } else if (clip) {
    frame = nearestFrame(clip, eventMs);
  }

  const sample = nearestSample(trip.samples, atMs);
  const position =
    event.lat != null && event.lon != null
      ? { lat: event.lat, lon: event.lon }
      : sample && { lat: sample.lat, lon: sample.lon };
  return { at: new Date(atMs).toISOString(), sample, position, clip, frame };
}

/** Events in the order they happened. `index` is the position in events.json, used in URLs. */
export function orderedEvents(trip: TripDetail) {
  return trip.events
    .map((event, index) => ({ event, index, at: eventContext(trip, event).at }))
    .sort((a, b) => Date.parse(a.at) - Date.parse(b.at) || a.index - b.index);
}

/** Frames are sampled at the middle of equal slices of the clip. */
export function frameOffsetMs(clip: VisionClip, frame: number): number {
  const duration = clip.probe?.duration_s ?? 0;
  return clip.sampled > 0 ? (duration * 1000 * (frame + 0.5)) / clip.sampled : 0;
}

function clipContains(clip: VisionClip, atMs: number): boolean {
  if (!clip.started_at) return false;
  const start = Date.parse(clip.started_at);
  return atMs >= start && atMs <= start + (clip.probe?.duration_s ?? 0) * 1000;
}

function nearestFrame(clip: VisionClip, atMs: number): number | null {
  if (!clip.started_at || clip.sampled < 1) return null;
  const start = Date.parse(clip.started_at);
  let best = 0;
  for (let index = 1; index < clip.sampled; index += 1) {
    const gap = Math.abs(start + frameOffsetMs(clip, index) - atMs);
    if (gap < Math.abs(start + frameOffsetMs(clip, best) - atMs)) best = index;
  }
  return best;
}

function nearestSample(samples: TrackSample[], atMs: number): TrackSample | null {
  let best: TrackSample | null = null;
  let bestGap = MAX_FIX_GAP_MS;
  for (const sample of samples) {
    const gap = Math.abs(Date.parse(sample.at) - atMs);
    if (gap <= bestGap) {
      best = sample;
      bestGap = gap;
    }
  }
  return best;
}
