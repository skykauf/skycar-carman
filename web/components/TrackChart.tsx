import type { TrackSample } from "@/lib/types";

type Props = {
  samples: TrackSample[];
  /** Event to mark on the track and the speed bars. */
  mark?: { at: string; lat: number; lon: number } | null;
};

export function TrackChart({ samples, mark }: Props) {
  if (samples.length < 2) {
    return <p className="text-sm text-stone-400">No track to draw.</p>;
  }

  const lats = samples.map((sample) => sample.lat);
  const lons = samples.map((sample) => sample.lon);
  const minLat = Math.min(...lats);
  const maxLat = Math.max(...lats);
  const minLon = Math.min(...lons);
  const maxLon = Math.max(...lons);
  const spanLat = Math.max(maxLat - minLat, 1e-6);
  const spanLon = Math.max(maxLon - minLon, 1e-6);
  const project = (point: { lat: number; lon: number }) => ({
    x: 24 + 552 * ((point.lon - minLon) / spanLon),
    y: 168 - 140 * ((point.lat - minLat) / spanLat),
  });
  const points = samples
    .map((sample) => {
      const { x, y } = project(sample);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const start = project(samples[0]);
  const end = project(samples[samples.length - 1]);
  const peak = Math.max(...samples.map((sample) => sample.speed_mps), 0.1);
  const barWidth = 552 / samples.length;
  const marked = mark ? project(mark) : null;
  const markedBar = mark ? nearestIndex(samples, Date.parse(mark.at)) : -1;

  return (
    <div>
      <svg viewBox="0 0 600 280" className="h-auto w-full" role="img" aria-label="Track and speed">
        <text x="24" y="14" className="fill-stone-400" fontSize="12">
          Track
        </text>
        <polyline fill="none" stroke="#f5c16c" strokeWidth="2.5" points={points} />
        <circle cx={start.x} cy={start.y} r="6" fill="#4ade80" stroke="#10140f" strokeWidth="2" />
        <circle cx={end.x} cy={end.y} r="6" fill="#f87171" stroke="#10140f" strokeWidth="2" />
        {marked && (
          <circle cx={marked.x} cy={marked.y} r="8" fill="none" stroke="#ffffff" strokeWidth="3" />
        )}
        <text x="24" y="196" className="fill-stone-400" fontSize="12">
          Speed
        </text>
        {samples.map((sample, index) => {
          const height = 64 * (sample.speed_mps / peak);
          return (
            <rect
              key={`${sample.at}-${index}`}
              x={24 + index * barWidth}
              y={268 - height}
              width={Math.max(barWidth - 0.4, 0.4)}
              height={height}
              fill="#7dd3c7"
            />
          );
        })}
        {markedBar >= 0 && (
          <line
            x1={24 + (markedBar + 0.5) * barWidth}
            x2={24 + (markedBar + 0.5) * barWidth}
            y1="202"
            y2="270"
            stroke="#ffffff"
            strokeWidth="2"
          />
        )}
      </svg>
      <p className="mt-2 flex flex-wrap gap-4 text-xs text-stone-400">
        <Key color="bg-green-400" label="Start" />
        <Key color="bg-red-400" label="Destination" />
        {mark && <Key color="border-2 border-white" label="This event" />}
      </p>
    </div>
  );
}

function Key({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-2">
      <span className={`size-2.5 rounded-full ${color}`} />
      {label}
    </span>
  );
}

function nearestIndex(samples: TrackSample[], atMs: number): number {
  let best = 0;
  samples.forEach((sample, index) => {
    const gap = Math.abs(Date.parse(sample.at) - atMs);
    if (gap < Math.abs(Date.parse(samples[best].at) - atMs)) best = index;
  });
  return best;
}
