# Data model

Identifiers are UUIDs. Timestamps are UTC ISO-8601. Hashes are SHA-256 hex. The phone is the source of truth until the server acknowledges a matching hash.

## Device

| Field | Notes |
| --- | --- |
| `device_id` | Created on first launch, stored in the Keychain |
| `display_name` | User label, default "iPhone" |
| `paired_at` | Set when the home server accepts the device |
| `app_version` | Last version that wrote data |

The device token is Keychain-only, accessible after first unlock, and is not part of exported trip files.

## Trip

| Field | Notes |
| --- | --- |
| `trip_id` | UUID |
| `device_id` | Owner |
| `started_at` / `ended_at` | `ended_at` empty while recording |
| `start_reason` | `manual` |
| `end_reason` | `manual`, `stationary`, `storage`, `interruption` |
| `distance_m` | From the track |
| `clip_count` | |
| `video_gap_count` | Camera interruptions |
| `upload_state` | `local`, `queued`, `partial`, `stored` |
| `locked` | True if any clip is locked |

## Clip

A clip is one finalized video segment.

| Field | Notes |
| --- | --- |
| `clip_id` | UUID |
| `trip_id` | Parent |
| `index` | 0-based order in the trip |
| `started_at` / `ended_at` | |
| `duration_ms` | |
| `codec` | `hevc` or `h264` |
| `width` / `height` / `fps` | |
| `byte_size` | |
| `sha256` | Of the finalized file |
| `has_audio` | False whenever CarPlay was connected |
| `locked` | Incident lock |
| `lock_reason` | `manual`, `impact`, null |
| `local_path` | Phone only |
| `upload_state` | `local`, `queued`, `uploading`, `verifying`, `stored`, `failed` |
| `upload_offset` | Resume point |
| `server_acked_at` | |

## Event

Events annotate a trip. They are small JSON records and upload before or with the clips.

| Field | Notes |
| --- | --- |
| `event_id` | UUID |
| `trip_id` | |
| `clip_id` | Optional |
| `at` | Timestamp |
| `kind` | `trip_start`, `trip_end`, `incident_lock`, `camera_gap_start`, `camera_gap_end`, `thermal`, `storage_floor` |
| `detail` | Short machine string, no secrets |

## Track point and track chunk

Points are appended during the trip and sealed into chunks so upload can resume.

Track point:

| Field | Notes |
| --- | --- |
| `at` | Timestamp |
| `lat` / `lon` | WGS84 |
| `speed_mps` | Optional |
| `course_deg` | Optional |
| `h_accuracy_m` | |
| `altitude_m` | Optional |

Track chunk:

| Field | Notes |
| --- | --- |
| `chunk_id` | UUID |
| `trip_id` | |
| `seq` | Order |
| `started_at` / `ended_at` | |
| `point_count` | |
| `sha256` | Of the canonical JSON or GPX bytes |
| `upload_state` | Same states as clips |

The server stores chunks and can also materialize a single GPX per trip for export.

## Upload job

| Field | Notes |
| --- | --- |
| `job_id` | UUID |
| `object_kind` | `clip`, `track_chunk`, `event_batch`, `trip_manifest` |
| `object_id` | |
| `sha256` | |
| `byte_size` | |
| `state` | `queued`, `uploading`, `verifying`, `stored`, `failed` |
| `attempt` | |
| `last_error` | |
| `next_attempt_at` | |

A trip manifest lists clip hashes, chunk hashes, and events. The server marks the trip stored only when the manifest matches the objects it holds.

## Server index

The home server keeps the same trip, clip, event, and chunk fields, plus:

| Field | Notes |
| --- | --- |
| `stored_path` | Relative path under the storage root |
| `received_at` | |
| `verified_sha256` | |
| `retention_class` | `normal` or `locked` |

SQLite is enough for the index. Video bytes stay on the filesystem.
