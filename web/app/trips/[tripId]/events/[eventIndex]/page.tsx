import Link from "next/link";
import { notFound } from "next/navigation";
import { connection } from "next/server";

import { TrackChart } from "@/components/TrackChart";
import { eventContext, frameOffsetMs, orderedEvents } from "@/lib/events";
import {
  formatClock,
  formatDuration,
  formatSpeed,
  formatWhen,
  kindLabel,
  mapUrl,
} from "@/lib/format";
import { loadTrip } from "@/lib/source";
import type { TripEvent } from "@/lib/types";

export default async function EventPage({
  params,
}: PageProps<"/trips/[tripId]/events/[eventIndex]">) {
  await connection();
  const { tripId, eventIndex } = await params;
  if (!/^\d+$/.test(eventIndex)) notFound();
  const trip = await loadTrip(tripId);
  const index = Number(eventIndex);
  const event = trip?.events[index];
  if (!trip || !event) notFound();

  const { at, sample, position, clip, frame } = eventContext(trip, event);
  const order = orderedEvents(trip);
  const place = order.findIndex((item) => item.index === index);
  const previous = order[place - 1];
  const next = order[place + 1];
  const tripHref = `/trips/${trip.summary.trip_id}`;
  const thumb = (n: number) =>
    `/api/trips/${trip.summary.trip_id}/thumbs/${clip?.clip_id}-${n}.png`;

  return (
    <div className="space-y-8">
      <nav className="flex flex-wrap items-center justify-between gap-3 text-sm">
        <Link href={tripHref} className="text-amber-200 hover:underline">
          Back to trip
        </Link>
        <span className="flex items-center gap-4">
          {previous && (
            <Link href={`${tripHref}/events/${previous.index}`} className="text-amber-200 hover:underline">
              Previous
            </Link>
          )}
          <span className="text-stone-400">
            {place + 1} of {trip.events.length}
          </span>
          {next && (
            <Link href={`${tripHref}/events/${next.index}`} className="text-amber-200 hover:underline">
              Next
            </Link>
          )}
        </span>
      </nav>

      <section>
        <p className="text-xs tracking-[0.2em] text-amber-200 uppercase">Event</p>
        <h1 className="mt-2 text-3xl font-semibold">{kindLabel(event.kind)}</h1>
        <p className="mt-2 text-sm text-stone-400">
          {formatWhen(at)} · {event.severity} severity
        </p>
        <p className="mt-4 max-w-2xl text-stone-200">{event.meaning || event.detail}</p>
      </section>

      <section className="rounded-2xl border border-white/10 bg-white/5 p-4">
        <dl className="grid grid-cols-2 gap-4 text-sm lg:grid-cols-4">
          <Fact label="Time" value={formatClock(at)} />
          <Fact label="Speed" value={formatSpeed(sample?.speed_mps)} />
          {sample?.road && <Fact label="Road" value={sample.road} />}
          {sample?.speed_limit_mph != null && (
            <Fact label="Speed limit" value={`${sample.speed_limit_mph} mph`} />
          )}
          {event.value != null && <Fact label="Peak" value={peakLabel(event)} />}
          {event.duration_s != null && (
            <Fact label="Lasted" value={formatDuration(event.duration_s)} />
          )}
          <Fact label="Detected by" value={kindLabel(event.source)} />
          <Fact label="Detail" value={event.detail || "—"} />
          <div>
            <dt className="text-stone-500">Location</dt>
            <dd className="mt-1">
              {position ? (
                <a
                  href={mapUrl(position)}
                  target="_blank"
                  rel="noreferrer"
                  className="text-amber-200 hover:underline"
                >
                  {sample?.address ?? "Open in Maps"}
                </a>
              ) : (
                "No GPS fix nearby"
              )}
            </dd>
          </div>
        </dl>
      </section>

      <section>
        <h2 className="mb-3 text-lg font-semibold">Camera</h2>
        {clip && frame != null && frame < clip.sampled ? (
          <>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={thumb(frame)}
              alt={`Frame closest to ${kindLabel(event.kind)}`}
              className="aspect-video w-full max-w-xl rounded-xl bg-black object-cover"
            />
            <p className="mt-2 text-sm text-stone-400">
              Closest sampled frame, about {(frameOffsetMs(clip, frame) / 1000).toFixed(1)}s into
              clip {clip.clip_id.slice(0, 8)}
            </p>
            <div className="mt-4 flex flex-wrap gap-3">
              {Array.from({ length: clip.sampled }, (_, n) => (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  key={n}
                  src={thumb(n)}
                  alt={`Clip frame ${n}`}
                  className={`h-[63px] w-28 rounded-md bg-black object-cover ${
                    n === frame ? "ring-2 ring-white" : "opacity-60"
                  }`}
                />
              ))}
            </div>
          </>
        ) : (
          <p className="text-sm text-stone-400">No video frame covers this moment.</p>
        )}
      </section>

      <section className="rounded-2xl border border-white/10 bg-white/5 p-4">
        <h2 className="mb-3 text-lg font-semibold">Where it happened</h2>
        <TrackChart samples={trip.samples} mark={position && { at, ...position }} />
      </section>
    </div>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-stone-500">{label}</dt>
      <dd className="mt-1 break-words">{value}</dd>
    </div>
  );
}

function peakLabel(event: TripEvent): string {
  if (event.kind === "high_speed" || event.kind === "over_limit") return formatSpeed(event.value);
  return `${event.value?.toFixed(1)} m/s²`;
}
