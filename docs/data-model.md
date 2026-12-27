# Data model

Identifiers are UUIDs. Timestamps are UTC ISO-8601. Hashes are SHA-256 hex of the sealed ciphertext. The phone keeps a local object until every destination required by the trip policy acknowledges a matching hash, then deletes the local object.

## Device

| Field | Notes |
| --- | --- |
| `device_id` | Created on first launch, stored in the Keychain |
| `display_name` | User label, default "iPhone" |
| `paired_at` | Set when the home server accepts the device public key |
| `destination_policy` | `home`, `cloud`, or `home_and_cloud` |
| `app_version` | Last version that wrote data |

The device signing key, access token, archive key, and cloud credentials are Keychain-only and are not part of exported trip files. The public key is what the home server stores.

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
| `upload_state` | `local`, `queued`, `partial`, `confirmed`, `deleted_local` |
| `locked` | True if any clip is locked |
| `required_destinations` | Destination ids copied from the policy at trip end |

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
| `byte_size` | Size of the sealed object |
| `sha256` | Of the sealed ciphertext |
| `wrapped_content_key` | Content key wrapped to the archive key |
| `has_audio` | False whenever CarPlay was connected |
| `locked` | Incident lock |
| `lock_reason` | `manual`, `impact`, null |
| `local_path` | App-container path only. Never a Photos asset id |
| `upload_state` | `local`, `queued`, `uploading`, `verifying`, `confirmed`, `failed`, `delete_pending`, `deleted_local` |
| `deleted_at` | Set after local files are removed | |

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
| `sha256` | Of the sealed chunk bytes |
| `upload_state` | Same states as clips |

The server stores chunks and can also materialize a single GPX per trip for export.

## Destination

| Field | Notes |
| --- | --- |
| `destination_id` | UUID |
| `kind` | `home`, `s3`, `drive` |
| `display_name` | Owner label |
| `network_policy` | `private_path`, `wifi`, or `wifi_and_cellular` |
| `credential_ref` | Keychain item name, not the secret |

## Receipt

| Field | Notes |
| --- | --- |
| `receipt_id` | UUID |
| `destination_id` | |
| `object_kind` | |
| `object_id` | |
| `sha256` | Confirmed ciphertext hash |
| `stored_at` | |

## Upload job

| Field | Notes |
| --- | --- |
| `job_id` | UUID |
| `destination_id` | One job per object per required destination |
| `object_kind` | `clip`, `track_chunk`, `event_batch`, `trip_manifest` |
| `object_id` | |
| `sha256` | |
| `byte_size` | |
| `state` | `queued`, `uploading`, `verifying`, `confirmed`, `failed` |
| `upload_offset` | Resume point for this destination |
| `attempt` | |
| `last_error` | |
| `next_attempt_at` | |

A trip manifest lists clip hashes, chunk hashes, and events. A destination marks the trip confirmed only when the manifest matches the objects it holds. The phone deletes local objects only after every required destination has confirmed.

## Server index

The home server keeps the same trip, clip, event, and chunk fields, plus:

| Field | Notes |
| --- | --- |
| `stored_path` | Relative path of the sealed object under the storage root |
| `received_at` | |
| `verified_sha256` | Hash of the stored ciphertext |
| `retention_class` | `normal` or `locked` |
| `device_public_key` | Bound at pairing |

SQLite is enough for the index. Sealed object bytes stay on the filesystem.

Derived analysis objects, including metrics, samples, events, frame labels, watcher status, and review files, are specified in [analysis-api.md](analysis-api.md).
