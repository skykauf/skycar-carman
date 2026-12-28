import Link from "next/link";
import { notFound } from "next/navigation";
import { connection } from "next/server";

import { TrackChart } from "@/components/TrackChart";
import { orderedEvents } from "@/lib/events";
import {
  formatClock,
  formatCoverage,
  formatDuration,
  formatKm,
  formatSpeed,
  formatWhen,
  kindLabel,
  mapUrl,
  placeLabel,
} from "@/lib/format";
import { loadTrip } from "@/lib/source";
import type { Endpoint } from "@/lib/types";

export default async function TripPage({ params }: PageProps<"/trips/[tripId]">) {
  await connection();
  const { tripId } = await params;
  const trip = await loadTrip(tripId);
  if (!trip) notFound();

  const { summary, metrics, events, samples } = trip;
  const thumbs = summary.vision.clips.flatMap((clip) =>
    Array.from({ length: clip.sampled }, (_, index) => ({
      clipId: clip.clip_id,
      index,
      labels: clip.labels,
    })),
  );

  return (
    <div className="space-y-8">
      <p>
        <Link href="/" className="text-sm text-amber-200 hover:underline">
          All trips
        </Link>
      </p>
      <section>
        <p className="text-xs tracking-[0.2em] text-amber-200 uppercase">Trip</p>
        <h1 className="mt-2 font-mono text-2xl font-semibold">{summary.trip_id}</h1>
        <p className="mt-2 text-sm text-stone-400">
          {formatWhen(metrics.started_at)} · {summary.device.backend} · {summary.layout}
        </p>
      </section>

      <section className="grid gap-3 sm:grid-cols-2">
        <EndpointCard label="From" point={metrics.start} />
        <EndpointCard label="To" point={metrics.end} />
      </section>

      <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Distance" value={formatKm(metrics.distance_km)} />
        <Stat label="Duration" value={formatDuration(metrics.duration_s)} />
        <Stat label="Max speed" value={formatSpeed(metrics.max_speed_mps)} />
        <Stat label="Video coverage" value={formatCoverage(metrics.video_coverage)} />
      </section>

      <section className="rounded-2xl border border-white/10 bg-white/5 p-4">
        <h2 className="mb-3 text-lg font-semibold">Track and speed</h2>
        <TrackChart samples={samples} />
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
          <h2 className="mb-3 text-lg font-semibold">Metrics</h2>
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <Metric label="Moving" value={formatDuration(metrics.moving_time_s)} />
            <Metric label="Stopped" value={formatDuration(metrics.stopped_time_s)} />
            <Metric label="Average speed" value={formatSpeed(metrics.avg_speed_mps)} />
            <Metric label="Clips" value={String(metrics.clip_count)} />
            <Metric label="Track points" value={String(metrics.track_point_count)} />
            <Metric label="GPS gaps" value={String(metrics.gps_gap_count)} />
            <Metric label="Light" value={metrics.light.start ?? "—"} />
            <Metric label="Locked clips" value={String(metrics.locked_clip_count)} />
          </dl>
        </div>
        <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
          <h2 className="mb-3 text-lg font-semibold">Models</h2>
          <p className="text-sm text-stone-300">
            Track windows: {summary.sequence.window_count}. Labels:{" "}
            {labelList(summary.sequence.labels)}.
          </p>
          <ul className="mt-3 space-y-2 text-sm text-stone-300">
            {summary.vision.clips.map((clip) => (
              <li key={clip.clip_id} className="font-mono">
                {clip.clip_id.slice(0, 8)} · {clip.sampled} frames · {labelList(clip.labels)}
                {clip.probe?.duration_s != null ? ` · ${clip.probe.duration_s.toFixed(1)}s` : ""}
              </li>
            ))}
          </ul>
        </div>
      </section>

      <section className="overflow-hidden rounded-2xl border border-white/10">
        <h2 className="border-b border-white/10 px-4 py-3 text-lg font-semibold">Events</h2>
        {events.length === 0 && <p className="px-4 py-3 text-sm text-stone-400">No events.</p>}
        <ul className="divide-y divide-white/10 text-sm">
          {orderedEvents(trip).map(({ event, index, at }) => (
            <li key={index}>
              <Link
                href={`/trips/${summary.trip_id}/events/${index}`}
                className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 px-4 py-3 hover:bg-white/5 md:grid-cols-[8rem_11rem_5rem_1fr_auto]"
              >
                <span className="font-medium text-amber-200 md:order-2">{kindLabel(event.kind)}</span>
                <span className="text-stone-400 md:order-1">
                  {formatClock(at)}
                </span>
                <span className="hidden md:order-3 md:block">{event.severity}</span>
                <span className="col-span-2 text-stone-300 md:order-4 md:col-span-1">
                  {event.meaning || event.detail}
                </span>
                <span aria-hidden className="hidden text-stone-500 md:order-5 md:block">
                  →
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Sampled frames</h2>
        {thumbs.length === 0 ? (
          <p className="text-sm text-stone-400">No frames sampled.</p>
        ) : (
          <div className="flex flex-wrap gap-3">
            {thumbs.map((thumb) => (
              <figure key={`${thumb.clipId}-${thumb.index}`} className="w-40">
                {/* Private local thumbnails are served by this app, not a public CDN. */}
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={`/api/trips/${summary.trip_id}/thumbs/${thumb.clipId}-${thumb.index}.png`}
                  alt={`Clip ${thumb.clipId.slice(0, 8)} frame ${thumb.index}`}
                  className="h-[90px] w-40 rounded-md bg-black object-cover"
                />
              </figure>
            ))}
          </div>
        )}
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <NoteList title="Warnings" items={summary.warnings} empty="None" />
        <NoteList title="What this setup cannot know" items={summary.limits} empty="None" />
      </section>
    </div>
  );
}

function EndpointCard({ label, point }: { label: string; point?: Endpoint | null }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
      <p className="text-xs tracking-[0.16em] text-stone-400 uppercase">{label}</p>
      <p className="mt-2 text-lg font-semibold">{placeLabel(point)}</p>
      {point && (
        <p className="mt-1 text-sm text-stone-400">
          {formatClock(point.at)}
          {point.place && point.address ? ` · ${point.address}` : ""} ·{" "}
          <a
            href={mapUrl(point)}
            target="_blank"
            rel="noreferrer"
            className="text-amber-200 hover:underline"
          >
            Open in Maps
          </a>
        </p>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
      <p className="text-xs tracking-[0.16em] text-stone-400 uppercase">{label}</p>
      <p className="mt-2 text-lg font-semibold">{value}</p>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-stone-500">{label}</dt>
      <dd className="mt-1">{value}</dd>
    </div>
  );
}

function NoteList({ title, items, empty }: { title: string; items: string[]; empty: string }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
      <h2 className="mb-3 text-lg font-semibold">{title}</h2>
      <ul className="list-disc space-y-2 pl-5 text-sm text-stone-300">
        {(items.length ? items : [empty]).map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

function labelList(labels?: Record<string, number>): string {
  if (!labels || Object.keys(labels).length === 0) return "none";
  return Object.entries(labels)
    .map(([label, count]) => `${label} ${count}`)
    .join(", ");
}
