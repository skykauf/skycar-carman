export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null || Number.isNaN(seconds)) return "—";
  const whole = Math.max(0, Math.round(seconds));
  const hours = Math.floor(whole / 3600);
  const minutes = Math.floor((whole % 3600) / 60);
  const rest = whole % 60;
  if (hours > 0) return `${hours}h ${minutes}m`;
  if (minutes > 0) return `${minutes}m ${rest}s`;
  return `${rest}s`;
}

export function formatKm(km: number | null | undefined): string {
  if (km == null || Number.isNaN(km)) return "—";
  if (km < 1) return `${Math.round(km * 1000)} m`;
  return `${km.toFixed(2)} km`;
}

export function formatSpeed(mps: number | null | undefined): string {
  if (mps == null || Number.isNaN(mps)) return "—";
  return `${mps.toFixed(1)} m/s · ${(mps * 2.23694).toFixed(1)} mph`;
}

export function formatWhen(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  }).format(date) + " UTC";
}

export function formatClock(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat("en-US", {
    timeStyle: "medium",
    timeZone: "UTC",
  }).format(date) + " UTC";
}

/** The owner's name for a spot, else its street address. */
export function placeLabel(
  point: { address?: string | null; place?: string | null } | null | undefined,
): string {
  if (!point) return "No GPS fix";
  return point.place ?? point.address ?? "Address unknown";
}

export function mapUrl(point: { lat: number; lon: number }): string {
  const coords = `${point.lat},${point.lon}`;
  return `https://maps.apple.com/?ll=${coords}&q=${coords}`;
}

export function kindLabel(kind: string): string {
  const words = kind.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function formatCoverage(value: number | null | undefined): string {
  if (value == null || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

export function shortId(tripId: string): string {
  return tripId.slice(0, 8);
}
