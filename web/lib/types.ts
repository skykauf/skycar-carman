export type AnalysisIndex = {
  trip_count: number;
  distance_km: number;
  duration_s: number;
  event_count: number;
  trips: IndexTrip[];
};

export type IndexTrip = {
  trip_id: string;
  started_at: string | null;
  distance_km: number | null;
  duration_s: number | null;
  max_speed_mps: number | null;
  event_count: number | null;
  report?: string;
  start?: Endpoint | null;
  end?: Endpoint | null;
};

export type Endpoint = {
  lat: number;
  lon: number;
  at: string;
  address?: string | null;
  /** Owner-supplied name from the private places file, when one is nearby. */
  place?: string | null;
};

export type TripSummary = {
  trip_id: string;
  layout: string;
  device: { name: string; backend: string; detail: string };
  metrics: TripMetrics;
  event_count: number;
  sequence: {
    window_count: number;
    labels: Record<string, number>;
    backend?: string;
  };
  vision: {
    clips: VisionClip[];
    backend?: string;
    warnings?: string[];
  };
  warnings: string[];
  limits: string[];
};

export type TripMetrics = {
  trip_id: string;
  started_at: string | null;
  ended_at: string | null;
  start?: Endpoint | null;
  end?: Endpoint | null;
  duration_s: number;
  distance_m: number;
  distance_km: number;
  moving_time_s: number;
  stopped_time_s: number;
  avg_speed_mps: number | null;
  avg_moving_speed_mps: number | null;
  max_speed_mps: number | null;
  max_accel_mps2: number | null;
  max_decel_mps2: number | null;
  max_lateral_mps2: number | null;
  track_point_count: number;
  gps_gap_count: number;
  clip_count: number;
  locked_clip_count: number;
  video_duration_s: number;
  video_coverage: number | null;
  speed_histogram_mps: { from_mps: number; to_mps: number; count: number }[];
  light: {
    start: string | null;
    end: string | null;
    night_fraction: number | null;
  };
};

export type TripEvent = {
  at: string;
  kind: string;
  source: string;
  severity: string;
  clip_id: string | null;
  detail: string;
  meaning: string;
  value?: number | null;
  duration_s?: number;
  lat?: number;
  lon?: number;
  signals?: Record<string, number>;
};

export type TrackSample = {
  at: string;
  lat: number;
  lon: number;
  speed_mps: number;
  course_deg: number | null;
  accel_mps2: number | null;
  address?: string | null;
  road?: string | null;
  speed_limit_mph?: number | null;
  peak_accel_g?: number | null;
};

export type VisionClip = {
  clip_id: string;
  index?: number;
  started_at?: string | null;
  sampled: number;
  note?: string;
  labels?: Record<string, number>;
  locked?: boolean;
  probe?: {
    ok: boolean;
    codec?: string | null;
    width?: number | null;
    height?: number | null;
    duration_s?: number | null;
    error?: string;
  };
};

export type TripDetail = {
  summary: TripSummary;
  metrics: TripMetrics;
  events: TripEvent[];
  samples: TrackSample[];
};

export type AnalysisSource =
  | { kind: "filesystem"; root: string }
  | { kind: "remote"; baseUrl: string; token: string }
  | { kind: "unconfigured" };
