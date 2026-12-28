import Link from "next/link";
import { connection } from "next/server";

import { formatDuration, formatKm, formatSpeed, formatWhen, placeLabel, shortId } from "@/lib/format";
import { analysisSource, loadIndex } from "@/lib/source";

export default async function HomePage() {
  await connection();
  const source = analysisSource();
  const index = await loadIndex();

  if (!index) {
    return (
      <section className="rounded-2xl border border-white/10 bg-white/5 p-6">
        <h1 className="text-2xl font-semibold">No analysis data yet</h1>
        <p className="mt-3 max-w-2xl text-sm leading-6 text-stone-300">
          Point this app at a local analysis folder with <code>SKYCAR_ANALYSIS_DIR</code>, or at a
          private analysis API with <code>SKYCAR_ANALYSIS_API_URL</code>. Trip files stay off Vercel
          unless you choose to send them there.
        </p>
        <p className="mt-3 text-xs text-stone-500">Source: {source.kind}</p>
      </section>
    );
  }

  return (
    <div className="space-y-8">
      <section>
        <p className="text-xs tracking-[0.2em] text-amber-200 uppercase">Home review</p>
        <h1 className="mt-2 text-3xl font-semibold">Trips</h1>
        <p className="mt-2 text-sm text-stone-400">
          {index.trip_count} {index.trip_count === 1 ? "trip" : "trips"}, {formatKm(index.distance_km)}, {index.event_count} events.
        </p>
      </section>

      <section className="grid gap-3 sm:grid-cols-3">
        <Stat label="Trips" value={String(index.trip_count)} />
        <Stat label="Distance" value={formatKm(index.distance_km)} />
        <Stat label="Duration" value={formatDuration(index.duration_s)} />
      </section>

      <ul className="divide-y divide-white/10 overflow-hidden rounded-2xl border border-white/10">
        {index.trips.map((trip) => (
          <li key={trip.trip_id}>
            <Link
              href={`/trips/${trip.trip_id}`}
              className="block space-y-3 px-4 py-4 hover:bg-white/5"
            >
              <p className="flex flex-wrap justify-between gap-2 text-sm text-stone-400">
                <span>{formatWhen(trip.started_at)}</span>
                <span className="font-mono">{shortId(trip.trip_id)}</span>
              </p>
              <dl className="grid gap-2 sm:grid-cols-2">
                <Place label="From" value={placeLabel(trip.start)} />
                <Place label="To" value={placeLabel(trip.end)} />
              </dl>
              <p className="text-sm text-stone-300">
                {formatKm(trip.distance_km)} · {formatDuration(trip.duration_s)} · max{" "}
                {formatSpeed(trip.max_speed_mps)} · {trip.event_count ?? 0}{" "}
                {trip.event_count === 1 ? "event" : "events"}
              </p>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Place({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-3">
      <dt className="w-10 text-xs tracking-[0.16em] text-stone-400 uppercase">{label}</dt>
      <dd className="font-semibold text-amber-200">{value}</dd>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
      <p className="text-xs tracking-[0.16em] text-stone-400 uppercase">{label}</p>
      <p className="mt-2 text-2xl font-semibold">{value}</p>
    </div>
  );
}
