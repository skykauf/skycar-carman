# Analysis API

This document is the field reference for the local driving-analysis suite. It covers the trip objects the suite reads, every object it writes, the watcher status record, the review files, and the commands and local HTTP endpoints that return them.

Analysis runs on the owner's machine or home server. It does not upload footage, and it does not write results to Apple Photos or Google Photos. The public repository must not contain keys, tokens, real server addresses, or footage.

Related reading: [analysis.md](analysis.md), [analysis-web.md](analysis-web.md), [data-model.md](data-model.md), [storage.md](storage.md), [home-server.md](home-server.md), [sealed-format.md](sealed-format.md).

## Conventions

| Item | Rule |
| --- | --- |
| Identifiers | UUID strings. Analysis compares trip ids case-insensitively and otherwise keeps the id it read. |
| Timestamps in results | UTC, formatted `YYYY-MM-DDTHH:MM:SSZ`. Fractional seconds from the source are dropped when analysis rewrites a time. |
| Timestamps on input | ISO-8601. A trailing `Z` is accepted. A timestamp with no zone is treated as UTC. |
| Coordinates | WGS84 decimal degrees. Result coordinates are rounded to 6 decimal places, about 0.1 m. |
| Angles | Degrees. Course is 0 at north, increasing clockwise, stored in `[0, 360)`. |
| Speed | Meters per second. |
| Acceleration | Meters per second squared. |
| JSON `null` | The value was not recorded, could not be derived, or does not apply to that event kind. A missing key is not the same as `null`. Where a key is omitted for some event kinds, this document says so. |
| Names | Output JSON uses the snake_case names below. Input may use the phone's camelCase names. Analysis copies a camelCase field onto the snake_case name when the snake_case name is absent. |

Phone camelCase aliases that analysis accepts:

| Phone name | Analysis name |
| --- | --- |
| `tripId` | `trip_id` |
| `deviceId` | `device_id` |
| `startedAt` | `started_at` |
| `endedAt` | `ended_at` |
| `startReason` | `start_reason` |
| `endReason` | `end_reason` |
| `distanceM` | `distance_m` |
| `clipCount` | `clip_count` |
| `videoGapCount` | `video_gap_count` |
| `uploadState` | `upload_state` |
| `requiredDestinations` | `required_destinations` |
| `speedMps` | `speed_mps` |
| `courseDeg` | `course_deg` |
| `hAccuracyM` | `h_accuracy_m` |
| `altitudeM` | `altitude_m` |
| `eventId` | `event_id` |
| `tripId` on an event or clip | `trip_id` |
| `clipId` | `clip_id` |
| `durationMs` | `duration_ms` |
| `hasAudio` | `has_audio` |
| `lockReason` | `lock_reason` |
| `byteSize` | `byte_size` |
| `wrappedContentKey` | `wrapped_content_key` |
| `localPath` | `local_path` |
| `deletedAt` | `deleted_at` |

If a clip record has no `clip_id` and no `clipId`, analysis uses `object_id`.

## What the phone and the server record

The suite can only analyze fields that were written. These facts are not in the current capture design:

| Fact | Status |
| --- | --- |
| Continuous accelerometer or gyroscope log | Not recorded. The app uses the accelerometer only to lock a clip. `motion.jsonl` is read if an owner adds it later. |
| Posted speed limit, signs, signals, road name, lane | Not recorded. Analysis does not call a map service. |
| Driver identity, seatbelt, phone handling, cabin view | Not recorded. The camera faces the road. |
| Cabin audio | `has_audio` is false while CarPlay is connected. |
| Road picture during a camera gap | Video stops. The track may continue. |
| Wheel speed, steering angle, throttle, brake pressure | Not recorded. Speed and heading come from the phone location fix. |
| Heading from the compass | The location tracker starts heading updates, but a track point stores `course` from the location fix, not a compass heading. |
| Clip duration, codec, size, frame rate, audio, and lock on the home-server sidecar | The phone trip upload includes those clip fields. The ingest server copies them into `clips/{clip_id}.json` beside `object_id`, `object_kind`, `sha256`, `byte_size`, and `received_at`. |
| Trip distance, clip count, video-gap count, start reason, end reason, and lock on the home-server `trip.json` | The phone's home upload sends those trip fields, plus clip records and events, and the ingest server writes them to `trip.json`. |
| Event `clip_id` on the home-server event upload | The phone's home event upload sends `clip_id` when the event refers to a clip. |
| GPX | Analysis reads `tracks/trip.gpx` when chunk points are absent. The current ingest server stores sealed chunks and a metadata sidecar. It does not have to materialize GPX. |
| Manifest hash check | `manifest.json` lists object ids and hashes. The watcher waits until each listed clip and track chunk exists as `{id}.sealed`. It does not recompute SHA-256. |

## Layouts the suite reads

Phone, after local capture:

```
trips/{trip_id}/
  trip.json
  events.jsonl
  tracks/{chunk_id}.sealed
  clips/{clip_id}.sealed
  clips/{clip_id}.json
```

Home server, under the storage root:

```
devices/{device_id}/trips/{trip_id}/
  trip.json
  manifest.json
  events.jsonl
  tracks/{chunk_id}.sealed
  tracks/{chunk_id}.json
  clips/{clip_id}.sealed
  clips/{clip_id}.json
```

Analysis also accepts already-decrypted `.json` or `.jsonl` track chunks, `tracks/trip.gpx`, and decrypted `.mp4`, `.mov`, or `.m4v` clips. A `.capture` file is unfinished recorder output. Analysis leaves it sealed-or-not as found and adds a warning.

`discover` walks for `trip.json`. It ignores a `trip.json` whose path contains `clips` or `tracks`. If the same trip id appears more than once, the shallowest path wins.

Layout name stored on the summary:

| `layout` | When |
| --- | --- |
| `home_server` | The trip path contains both `devices` and `trips`. |
| `phone` | The trip path contains `trips` and is not a home-server path. |
| `trip_folder` | Any other folder that contains `trip.json`. |

## Sealed objects

A phone object starts with magic `SKY1`. A home-server object starts with magic `SKYS` and wraps the client blob with the storage key. Analysis opens both layers only when the matching local key is supplied. See [sealed-format.md](sealed-format.md).

| Condition | Result |
| --- | --- |
| Sealed file and no archive key | The object is skipped. Warning: the file is sealed and the archive key is required. |
| `SKYS` file and no storage key | The object is skipped. Warning: the file is wrapped by the home server and the storage key is required. |
| Key present but authentication fails | The object is skipped. Warning includes the seal error. |
| Plain `.json`, `.jsonl`, `.mp4`, `.mov`, or `.m4v` | Read without a key. |

Temporary plaintext exists only in a private scratch directory for the length of the run. Keys are not written into analysis output.

## Input: `trip.json`

`load_trip` requires this file. The in-memory trip object keeps every key that was present, after camelCase aliasing. Analysis itself uses the fields below. Other keys are ignored.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `trip_id` | string | Trip identifier. If absent, the folder name is used. | none | yes on disk | Phone trip record, or the home-server trip upload. |
| `device_id` | string | Device that recorded the trip. Not copied into analysis output. | none | yes | Phone or server trip record. |
| `started_at` | string | Trip start. Used for duration when `ended_at` is also present. | UTC time | yes | Trip record. If missing, metrics use the first track time. |
| `ended_at` | string | Trip end. Empty while the phone is still recording. | UTC time | yes | Trip record. If missing, metrics use the last track time. |
| `start_reason` | string | Why recording started. The app writes `manual`. | none | yes | Phone trip record. |
| `end_reason` | string | `manual`, `stationary`, `storage`, or `interruption`. Copied to metrics. | none | yes | Phone trip record. The current home-server trip upload does not send it. |
| `distance_m` | number | Distance the phone accumulated while recording. Analysis recomputes distance from the track and does not copy this field into metrics. | meters | yes | Phone trip record. |
| `clip_count` | integer | Clip count stored by the phone. Metrics count clips that analysis actually found. | clips | yes | Phone trip record. |
| `video_gap_count` | integer | Camera interruptions counted by the phone. Copied to metrics as `recorded_video_gap_count`. | gaps | yes | Phone trip record. |
| `upload_state` | string | `local`, `queued`, `partial`, `confirmed`, or `deleted_local`. Not copied into analysis output. | none | yes | Phone or server trip record. |
| `locked` | boolean | True if any clip was locked. Metrics count locked clips from clip records instead. | none | yes | Phone trip record. |
| `required_destinations` | array of string | Destination ids copied from the trip policy. Not copied into analysis output. | none | yes | Phone trip record. |
| `clips` | array of object | Optional clip records embedded in the phone trip file. Merged with `clips/{clip_id}.json`. | none | yes | Phone trip record. |
| `events` | array of object | Used only when `events.jsonl` is missing or empty. | none | yes | Phone trip record. |
| `chunks` | array of object | Track-chunk index on the phone record. Analysis reads chunk files, not this array. | none | yes | Phone trip record. |

## Input: track point

A track chunk decrypts to a JSON array of points, an object with a `points` array, one point object, or JSON lines. Points are sorted by time. Duplicates with the same timestamp and the same latitude and longitude rounded to 7 decimal places are dropped.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `at` | string | Fix time. Required. A point without a usable time is skipped. | UTC time | no | Phone location timestamp. |
| `lat` | number | Latitude. Required. | degrees | no | Phone location fix. |
| `lon` | number | Longitude. Required. | degrees | no | Phone location fix. |
| `speed_mps` | number | Speed reported by the location fix. The phone omits it when the fix speed is negative. A negative value is also ignored and speed is derived from distance and time. | m/s | yes | `CLLocation.speed`. |
| `course_deg` | number | Course reported by the location fix. The phone omits it when course is negative. Analysis wraps a present value into `[0, 360)`. | degrees | yes | `CLLocation.course`. |
| `h_accuracy_m` | number | Horizontal accuracy of the fix. The phone always writes this field. | meters | yes if an older or hand-built file omitted it | `CLLocation.horizontalAccuracy`. |
| `altitude_m` | number | Altitude. The phone omits it when vertical accuracy is negative. | meters | yes | `CLLocation.altitude`. GPS altitude is coarse. |

A GPX fallback reads `trkpt` latitude, longitude, `time`, optional `ele`, and optional extension elements named `speed` and `course`. GPX points do not carry horizontal accuracy.

## Input: track-chunk sidecar

The home server writes `tracks/{chunk_id}.json` beside the sealed chunk. That sidecar is metadata, not track points. Analysis skips a `.json` file that does not look like track points, then reads the `.sealed` chunk.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `object_id` | string | Chunk id. | none | no | Ingest server. |
| `object_kind` | string | `track_chunk`. | none | no | Ingest server. |
| `sha256` | string | SHA-256 hex of the stored ciphertext, before any later check the owner runs. The server stores the client-sealed hash it verified at upload. | hex | no | Ingest server. |
| `byte_size` | integer | Size of the uploaded object. | bytes | no | Ingest server. |
| `received_at` | string | When the server stored the object. | time string | no | Ingest server. |

The phone's own chunk index, stored inside the phone `trip.json` and not required by analysis, has `chunk_id`, `trip_id`, `seq`, `started_at`, `ended_at`, `point_count`, `sha256`, `upload_state`, and `receipts`.

## Input: clip record

Analysis builds one clip from the union of `clips/*.json`, embedded `trip.clips`, and media files. Sidecar values overwrite trip-embedded values when the sidecar value is not null.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `clip_id` | string | Clip identifier. If absent, the media file stem is used. | none | no after load | Phone clip record, or the file name. |
| `trip_id` | string | Parent trip. Defaults to the loaded trip id. | none | yes on disk | Phone clip record. |
| `index` | integer | Order in the trip. If absent, analysis assigns the discovery order. | none | yes on disk | Phone clip record. |
| `started_at` | string | Segment start. | UTC time | yes | Phone clip record. The home-server sidecar does not include it. |
| `ended_at` | string | Segment end. | UTC time | yes | Phone clip record. |
| `duration_ms` | integer | Segment length. Used for video coverage when present. | milliseconds | yes | Phone clip record. |
| `codec` | string | `hevc` or `h264` on the phone record. | none | yes | Phone clip record. |
| `width` | integer | Frame width. | pixels | yes | Phone clip record. |
| `height` | integer | Frame height. | pixels | yes | Phone clip record. |
| `fps` | number | Frame rate. | frames per second | yes | Phone clip record. |
| `has_audio` | boolean | Whether the segment has an audio track. False while CarPlay was connected. | none | yes | Phone clip record. A missing value is not counted as an audio clip. |
| `locked` | boolean | Incident lock. Missing is treated as false. | none | yes on disk | Phone clip record. |
| `lock_reason` | string | `manual`, `impact`, or null. | none | yes | Phone clip record. |
| `byte_size` | integer | Size of the sealed object. Read if present. Not copied into analysis output. | bytes | yes | Phone clip record or home-server sidecar. |
| `sha256` | string | Ciphertext hash. Not copied into analysis output. | hex | yes | Phone clip record or home-server sidecar. |
| `wrapped_content_key` | string | Content key wrapped to the archive key. The sealed file also carries the wrapped key. Not copied into analysis output. | encoded bytes | yes | Phone clip record. |
| `local_path` | string | App-container path. Never a Photos asset id. Not copied into analysis output. | none | yes | Phone clip record. |
| `upload_state` | string | Clip upload state. Not copied into analysis output. | none | yes | Phone clip record. |
| `deleted_at` | string | Set after the phone removes local files. Not copied into analysis output. | UTC time | yes | Phone clip record. |
| `object_id` | string | Home-server sidecar id. Used as `clip_id` when `clip_id` is absent. | none | yes | Ingest server. |
| `object_kind` | string | `clip` on the home-server sidecar. | none | yes | Ingest server. |
| `received_at` | string | When the server stored the clip. | time string | yes | Ingest server. |

Loaded clip fields that analysis keeps in memory, and uses while writing results:

| Field | Type | Meaning | Null |
| --- | --- | --- | --- |
| `media_path` | string | Path of decrypted or plaintext video in the scratch directory or trip folder. | yes, when video was missing or not decrypted |
| `sealed` | boolean | True when the clip file was a `.sealed` object. | no |
| `notes` | array of string | Load notes, such as `sealed clip was not decrypted`. | no, may be empty |

## Input: event

Events come from `events.jsonl`. The reader accepts one JSON object per line and also pretty-printed objects. If that file yields no records, analysis uses `trip.events`.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `event_id` | string | Event identifier. | none | yes | Phone. The server assigns an id if the upload omitted one. |
| `trip_id` | string | Parent trip. Defaults to the loaded trip id. | none | yes on disk | Phone or server. |
| `clip_id` | string | Clip the event refers to. | none | yes | Phone event record. The current home event upload does not send this field, so server `events.jsonl` may lack it. |
| `at` | string | Event time. Required. A record without a usable time is skipped. | UTC time | no | Phone. |
| `kind` | string | `trip_start`, `trip_end`, `incident_lock`, `camera_gap_start`, `camera_gap_end`, `thermal`, `storage_floor`, or another marker the writer used. A missing kind becomes `unknown`. | none | yes on disk | Phone. |
| `detail` | string | Short machine string. No secrets. | none | yes, stored as `""` | Phone. |

Recorded kinds and the meaning analysis attaches:

| `kind` | Severity | Meaning |
| --- | --- | --- |
| `trip_start` | `low` | The trip started. |
| `trip_end` | `low` | The trip ended. |
| `incident_lock` | `high` | The current and previous segments were locked after a manual tap or an accelerometer spike. |
| `camera_gap_start` | `medium` | Video stopped. The track may still have continued. |
| `camera_gap_end` | `low` | Video resumed. |
| `thermal` | `medium` | The phone reported thermal pressure. |
| `storage_floor` | `high` | Free space fell to the storage floor. |
| any other kind | `low` | Recorded trip marker. |

## Input: `motion.jsonl`

Optional. One JSON object per line. The current app does not write this file.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `at` | string | Sample time. Required. | UTC time | no | Owner-supplied motion log. |
| `ax` | number | Acceleration on the device x axis. | m/s² | yes | Motion log. |
| `ay` | number | Acceleration on the device y axis. | m/s² | yes | Motion log. |
| `az` | number | Acceleration on the device z axis. A phone at rest reads about gravity on one axis. | m/s² | yes | Motion log. |
| `gx` | number | Rotation rate on the device x axis. Loaded and unused by metrics and events. | degrees or radians per second, as the writer chose | yes | Motion log. |
| `gy` | number | Rotation rate on the device y axis. Loaded and unused. | same as `gx` | yes | Motion log. |
| `gz` | number | Rotation rate on the device z axis. Loaded and unused. | same as `gx` | yes | Motion log. |

A motion event is emitted only when `ax`, `ay`, and `az` are all present and the magnitude is at least 25 m/s².

## Input: `manifest.json`

Written by the ingest server from the phone's manifest upload. The watcher uses it only to decide whether a trip is ready.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `clips` | array of object | Clips the trip declared. | none | yes, treated as empty | Phone manifest upload, stored by the server. |
| `clips[].id` | string | Clip id. `clip_id` is accepted if `id` is absent. | none | yes, and then that entry is ignored | Phone. |
| `clips[].sha256` | string | Hash of the client-sealed clip. Not checked by the watcher. | hex | yes | Phone. |
| `clips[].locked` | boolean | Whether the clip was locked. Not used by the watcher. | none | yes | Phone. |
| `track_chunks` | array of object | Track chunks the trip declared. | none | yes, treated as empty | Phone. |
| `track_chunks[].id` | string | Chunk id. `chunk_id` is accepted if `id` is absent. | none | yes, and then that entry is ignored | Phone. |
| `track_chunks[].sha256` | string | Hash of the client-sealed chunk. Not checked by the watcher. | hex | yes | Phone. |
| `events` | array of object | Event-batch declaration. The phone seals the event batch and sends that object's id and ciphertext hash. The watcher does not read this array. | none | yes | Phone. |
| `events[].id` | string | Sealed event-batch object id. | none | yes | Phone. |
| `events[].sha256` | string | SHA-256 of the sealed event batch. | hex | yes | Phone. |
| `manifest` | object | Optional nested manifest receipt used by the server's own confirmation check. The watcher does not read it. | none | yes | Server confirmation path, if present. |

A trip is ready when every listed clip id has `clips/{id}.sealed` and every listed chunk id has `tracks/{id}.sealed`. If any are missing, the watcher reports `waiting` and names up to four missing ids.

If `manifest.json` is absent, readiness falls back to `trip.json`:

| Condition | Ready | Detail |
| --- | --- | --- |
| No `trip.json` | no | `no trip.json` |
| `trip.json` is not JSON | no | `trip.json is unreadable` |
| `ended_at` and `endedAt` are both empty | no | `trip still open` |
| Trip has ended, and there is no `.sealed` file and no `tracks` directory | no | `no track or clips yet` |
| Trip has ended and a sealed file or `tracks` directory exists | yes | `ended trip` |
| `manifest.json` is not JSON | no | `manifest is unreadable` |
| Manifest objects are all present | yes | `manifest complete` |

## Derived track sample

`samples.json` is an array of these objects, one per loaded track point, in time order. The in-memory sample also has `t`, seconds from the first point, and `yaw_rate_dps`. Those two are used for events and the sequence model. They are not written to `samples.json`.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `at` | string | Sample time. | UTC time | no | Track point. |
| `lat` | number | Latitude. | degrees | no | Track point, rounded to 6 decimals. |
| `lon` | number | Longitude. | degrees | no | Track point, rounded to 6 decimals. |
| `speed_mps` | number | Speed used for metrics. | m/s | no | GPS speed when present and not negative. Otherwise distance to the previous fix divided by the time gap. The first point uses the next fix. If that gap is not positive, speed is `0` and `speed_source` is `missing`. |
| `course_deg` | number | Course used for heading and cornering. | degrees | yes | Recorded course when present. Otherwise the bearing from the previous fix, if the fixes are at least 1 m apart. The first point may use the bearing to the next fix. If the move is shorter than 1 m, the previous recorded course is kept, which may be null. |
| `accel_mps2` | number | Change in speed since the previous sample, divided by the time gap. Negative is slowing. | m/s² | yes on the first sample, and when the time gap is not positive | Derived. |
| `lateral_mps2` | number | Mean speed times heading-change rate. | m/s² | yes when course is missing on either sample, on the first sample, or when the time gap is not positive | Derived. |
| `altitude_m` | number | Altitude copied from the track point. Not rounded again. | meters | yes | Track point. |
| `h_accuracy_m` | number | Horizontal accuracy copied from the track point. | meters | yes | Track point. |
| `speed_source` | string | `gps`, `derived`, or `missing`. | none | no | How `speed_mps` was obtained. |

Rounding on write: speed, acceleration, and lateral acceleration to 3 decimals; course to 1 decimal.

## Map and motion fields

Track points may carry `peak_accel_g` and `peak_rotation_dps` (phone names `peakAccelG`, `peakRotationDps`): the largest user acceleration and rotation rate since the previous fix, or null. Both are copied to `samples.json`.

With an offline map, each sample also has `address`, `road`, and `speed_limit_mph`, and `metrics.start` and `metrics.end` have `address`. Any of these may be null.

Two more event kinds exist. `over_limit` (source `map`, `medium`) is at least 5 s at 10 mph or more above the mapped limit, with `value` in m/s and `duration_s`. `jolt` (source `motion`, `medium`) is a `peak_accel_g` of 0.6 or more. A `stop` near a mapped sign or signal says so in `detail`.

## Metrics

`metrics.json` and `summary.metrics` are the same object.

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `trip_id` | string | Trip identifier. | none | no | Loaded trip. |
| `started_at` | string | Start time. The trip record value is kept as written. If it is absent, the first sample time is formatted. | UTC time | yes, when there is no trip start and no sample | Trip record or track. |
| `ended_at` | string | End time, chosen the same way from the trip record or the last sample. | UTC time | yes, when there is no trip end and no sample | Trip record or track. |
| `end_reason` | string | Trip end reason. | none | yes | Trip record. |
| `duration_s` | number | Trip length. Uses trip start and end when both exist. Otherwise the span of the samples. | seconds | no, `0` if unknown | Trip times or track. |
| `distance_m` | number | Sum of haversine steps between consecutive samples. A step is dropped when the time gap is not positive, the gap is over 30 s, or the step is longer than `max(80, (speed_prev + speed_cur) * dt * 2.5 + 25)` meters. | meters | no | Track. |
| `distance_km` | number | `distance_m / 1000`. | kilometers | no | Derived. |
| `moving_time_s` | number | Seconds in intervals where the later or earlier sample is at least 1.5 m/s. | seconds | no | Derived. |
| `stopped_time_s` | number | Seconds in intervals where the later or earlier sample is under 0.8 m/s. | seconds | no | Derived. |
| `avg_speed_mps` | number | Mean of all sample speeds, including stops. | m/s | yes, when there are no samples | Derived. |
| `avg_moving_speed_mps` | number | Mean speed of samples at or above 1.5 m/s. | m/s | yes, when no sample is moving | Derived. |
| `max_speed_mps` | number | Highest sample speed. | m/s | yes, when there are no samples | Derived. |
| `speed_p50_mps` | number | Median sample speed. | m/s | yes, when there are no samples | Derived. |
| `speed_p85_mps` | number | 85th percentile sample speed. | m/s | yes, when there are no samples | Derived. |
| `speed_p95_mps` | number | 95th percentile sample speed. | m/s | yes, when there are no samples | Derived. |
| `max_accel_mps2` | number | Largest positive speed change. | m/s² | yes, when no sample has acceleration | Derived. |
| `max_decel_mps2` | number | Most negative speed change. | m/s² | yes, when no sample has acceleration | Derived. |
| `max_lateral_mps2` | number | Largest absolute lateral acceleration. | m/s² | yes, when no sample has lateral acceleration | Derived. |
| `elevation_gain_m` | number | Sum of altitude rises greater than 0.8 m. | meters | yes, when fewer than two altitude values exist | Track altitude. |
| `elevation_loss_m` | number | Sum of altitude drops greater than 0.8 m, as a positive number. | meters | yes, when fewer than two altitude values exist | Track altitude. |
| `min_altitude_m` | number | Lowest recorded altitude. | meters | yes, when no altitude was recorded | Track altitude. |
| `max_altitude_m` | number | Highest recorded altitude. | meters | yes, when no altitude was recorded | Track altitude. |
| `heading_change_deg` | number | Sum of absolute shortest heading changes between consecutive samples that both have a course. | degrees | yes, when no such pair exists | Derived. |
| `track_point_count` | integer | Number of samples. | points | no | Track. |
| `gps_gap_count` | integer | Number of gaps longer than 5 s between consecutive samples. | gaps | no | Track. |
| `gps_gap_s` | number | Sum of those gap lengths. | seconds | no | Track. |
| `mean_h_accuracy_m` | number | Mean horizontal accuracy of samples that have it. | meters | yes, when no sample has accuracy | Track. |
| `max_h_accuracy_m` | number | Worst horizontal accuracy. Larger is worse. | meters | yes, when no sample has accuracy | Track. |
| `low_accuracy_point_count` | integer | Samples whose horizontal accuracy is greater than 40 m. | points | no | Track. |
| `speed_from_gps_count` | integer | Samples whose speed came from the location fix. | points | no | Derived. |
| `speed_derived_count` | integer | Samples whose speed was computed from distance and time. | points | no | Derived. |
| `clip_count` | integer | Clips analysis loaded. | clips | no | Clip records and media files. |
| `locked_clip_count` | integer | Loaded clips with `locked` true. | clips | no | Clip records. |
| `video_duration_s` | number | Sum of clip durations. Uses `duration_ms` when present, otherwise the span from `started_at` to `ended_at`. | seconds | no | Clip records. |
| `video_coverage` | number | `video_duration_s / duration_s`, capped at 1. | fraction | yes, when duration is not positive | Derived. |
| `recorded_video_gap_count` | integer | Phone `video_gap_count`. | gaps | yes | Trip record. |
| `audio_clip_count` | integer | Clips whose `has_audio` is true. | clips | no | Clip records. |
| `start` | object | First sample endpoint. | none | yes, when there are no samples | Track. |
| `end` | object | Last sample endpoint. | none | yes, when there are no samples | Track. |
| `bounds` | object | Axis-aligned latitude and longitude box. | degrees | yes, when there are no samples | Track. |
| `light` | object | Day, twilight, or night from solar elevation. | none | no | Derived from latitude, longitude, and UTC time. |
| `motion` | object | Motion-log summary. | none | no | `motion.jsonl`, or a note that the log is absent. |
| `speed_histogram_mps` | array of object | Sample counts in fixed speed bins. A speed above 60 m/s is outside the bins and is not counted. A speed of exactly 60 m/s is counted in the last bin. An empty track yields an empty array. | none | no | Derived. |

Endpoint object, used by `start` and `end`:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `lat` | number | Latitude. | degrees | no |
| `lon` | number | Longitude. | degrees | no |
| `at` | string | Sample time. | UTC time | no |

Bounds object:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `min_lat` | number | Southernmost sample. | degrees | no |
| `max_lat` | number | Northernmost sample. | degrees | no |
| `min_lon` | number | Westernmost sample. | degrees | no |
| `max_lon` | number | Easternmost sample. | degrees | no |

Light object:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `start` | string | Light label at the first sample. | none | yes, when there are no samples |
| `end` | string | Light label at the last sample. | none | yes, when there are no samples |
| `start_solar_elevation_deg` | number | Approximate solar elevation at the start. | degrees | omitted when there are no samples |
| `end_solar_elevation_deg` | number | Approximate solar elevation at the end. | degrees | omitted when there are no samples |
| `night_fraction` | number | Fraction of up to about 40 evenly spaced samples labeled `night`. | fraction | yes, when there are no samples |

Light labels: `day` at elevation 0° or higher, `civil_twilight` from -6° up to but not including 0°, `nautical_twilight` from -12° up to but not including -6°, otherwise `night`. Weather, tunnels, and headlights are not known. With no samples, `light` is `{"start": null, "end": null, "night_fraction": null}`.

Motion object when `motion.jsonl` is absent:

| Field | Type | Meaning | Null |
| --- | --- | --- | --- |
| `present` | boolean | Always false. | no |
| `sample_count` | integer | Always 0. | no |
| `note` | string | States that the capture design records a spike only as `incident_lock`, and that a continuous log is used when `motion.jsonl` is present. | no |

Motion object when the file is present:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `present` | boolean | Always true. | none | no |
| `sample_count` | integer | Lines loaded, including lines whose axes were incomplete. | samples | no |
| `peak_accel_mps2` | number | Largest magnitude of `ax`, `ay`, `az`. | m/s² | yes, when no sample had all three axes |
| `mean_accel_mps2` | number | Mean of those magnitudes. | m/s² | omitted when no sample had all three axes |

Histogram bin:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `from_mps` | number | Inclusive lower edge. | m/s | no |
| `to_mps` | number | Exclusive upper edge, except the last bin follows the histogram library's usual right edge. | m/s | no |
| `count` | integer | Samples in the bin. | points | no |

Bin edges: 0, 1.5, 5, 10, 15, 20, 25, 30, 40, 60.

## Events

`events.json` is an array sorted by `at`. Every event has the common fields. Extra fields depend on the kind. A key that a kind does not use is omitted, except `clip_id`, which is present and may be null.

Common fields:

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `at` | string | Event time. For a span, this is the start of the span. | UTC time | no | Recorded event, clip start, sample time, or motion sample. A vision event with no clip start uses `1970-01-01T00:00:00Z`. |
| `kind` | string | Event kind. See the tables below. | none | no | Detector or recorded marker. |
| `source` | string | `recorded`, `clip`, `track`, `motion`, `sequence_model`, or `vision_model`. | none | no | Which detector wrote the event. |
| `severity` | string | `low`, `medium`, or `high`. A review rank, not a legal finding. | none | no | Assigned by the detector. |
| `clip_id` | string | Related clip. | none | yes | Recorded event, locked clip, or vision event. |
| `detail` | string | Short detector text, such as a peak and a duration. | none | no, may be empty | Detector. |
| `meaning` | string | Sentence a person can read on the review page. | none | no | Detector. |

Extra fields:

| Field | Type | Meaning | Units | Null | Present on |
| --- | --- | --- | --- | --- | --- |
| `value` | number | Peak acceleration, peak speed, or motion magnitude. | m/s² for brake, accel, corner, and motion; m/s for high speed | yes if the peak sample had no value | `hard_brake`, `hard_accel`, `hard_corner`, `high_speed`, `motion_spike` |
| `duration_s` | number | Length of the span, or of the GPS gap. | seconds | no when present | `hard_brake`, `hard_accel`, `hard_corner`, `stop`, `gps_gap`, `high_speed` |
| `lat` | number | Latitude at the start of the span, or at the sequence window's last sample. | degrees | no when present | track threshold events, `stop`, `high_speed`, sequence events |
| `lon` | number | Longitude at the same point. | degrees | no when present | same as `lat` |
| `signals` | object | Frame measurements. See frame signals. | none | no when present | `vision_low_light`, `vision_obstructed`, `vision_glare` |

`gps_gap` does not include `lat` or `lon`.

Detected kinds:

| `kind` | Source | Severity | Rule |
| --- | --- | --- | --- |
| `hard_brake` | `track` | `medium` | Acceleration at or below -3.0 m/s² for at least 0.8 s. |
| `hard_accel` | `track` | `medium` | Acceleration at or above 2.5 m/s² for at least 0.8 s. |
| `hard_corner` | `track` | `medium` | Absolute lateral acceleration at or above 3.5 m/s², and speed at least 4.0 m/s, for at least 0.8 s. |
| `stop` | `track` | `low` | Speed under 0.8 m/s for at least 8 s. A light, traffic, and a park are not distinguished. |
| `gps_gap` | `track` | `low` | More than 5 s between consecutive samples. |
| `high_speed` | `track` | `medium` | Speed at or above 31.3 m/s, about 70 mph. The posted limit is unknown. |
| `locked_clip` | `clip` | `high` | Clip `locked` is true and `started_at` is present. `detail` is `lock_reason`, or `locked` if the reason is missing. A locked clip with no start time does not emit this event. |
| `motion_spike` | `motion` | `high` | Motion magnitude at least 25 m/s². |
| `sequence_brake` | `sequence_model` | `low` | Track-window label `brake` with confidence at least 0.7. |
| `sequence_accel` | `sequence_model` | `low` | Track-window label `accel` with confidence at least 0.7. |
| `sequence_turn` | `sequence_model` | `low` | Track-window label `turn` with confidence at least 0.7. |
| `vision_low_light` | `vision_model` | `low` | A sampled frame labeled `low_light` with confidence at least 0.6. |
| `vision_obstructed` | `vision_model` | `low` | A sampled frame labeled `obstructed` with confidence at least 0.6. |
| `vision_glare` | `vision_model` | `low` | A sampled frame labeled `glare` with confidence at least 0.6. |

Neighboring events of kind `hard_brake`, `hard_accel`, `hard_corner`, `high_speed`, or `motion_spike` are dropped when they share a kind and source and start within 2 s of the kept event. Sequence events of the same kind closer than 6 s are also thinned. Recorded events are not merged with detected events of a different kind. An `incident_lock` and a `locked_clip` can both appear for the same stop.

## Frame labels and signals

Each sampled frame is classified in memory as `road`, `low_light`, `obstructed`, or `glare`. The per-frame label, confidence, and score map are not written to their own file. They are folded into the clip summary, the thumbnail set, and vision events.

In-memory frame label, which appears inside a vision event only through `detail` and `signals`:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `label` | string | Winning class. | none | no |
| `confidence` | number | Winning class probability, rounded to 3 decimals. | fraction | no |
| `scores` | object | Probability of each vision class, each rounded to 3 decimals. | fraction | no |
| `signals` | object | Measurements on the 160 by 90 sampled frame. | none | no |

Frame signals:

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `brightness` | number | Mean grayscale value. | 0 to 255 | no | Sampled frame. |
| `contrast` | number | Standard deviation of grayscale. | 0 to 255 scale | no | Sampled frame. |
| `sharpness` | number | Mean absolute difference between each pixel and its upper-left neighbor. | grayscale units | no | Sampled frame. |
| `glare_fraction` | number | Fraction of pixels with grayscale above 245. | fraction | no | Sampled frame. |
| `dark_fraction` | number | Fraction of pixels with grayscale below 18. | fraction | no | Sampled frame. |

Vision clip row, stored in `summary.vision.clips`:

| Field | Type | Meaning | Units | Null | Source |
| --- | --- | --- | --- | --- | --- |
| `clip_id` | string | Clip identifier. | none | no | Loaded clip. |
| `index` | integer | Clip order. | none | omitted when the clip had no decrypted video | Loaded clip. |
| `started_at` | string | Clip start. Null when the clip record has no start. | UTC time | omitted when the clip had no decrypted video | Clip record. |
| `sampled` | integer | Frames successfully sampled. May be less than the requested `--frames` count. | frames | no | Local ffmpeg sampling. |
| `note` | string | `no decrypted video` when the clip had no media path. | none | omitted when video was sampled | Load result. |
| `labels` | object | Count of sampled frames for each label that occurred. Labels with a zero count are omitted. | frames | omitted when video was not sampled | Frame model. |
| `probe` | object | ffprobe result for the decrypted file. | none | omitted when video was not sampled | Local ffprobe. |
| `locked` | boolean | Clip lock flag. | none | omitted when video was not sampled | Clip record. |

Probe object:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `ok` | boolean | True when ffprobe returned a video stream description. | none | no |
| `error` | string | Failure text. Present when `ok` is false. | none | omitted when `ok` is true |
| `codec` | string | Video codec name from the file. | none | yes, when the stream omitted it |
| `width` | integer | Frame width. | pixels | yes |
| `height` | integer | Frame height. | pixels | yes |
| `duration_s` | number | Container duration. | seconds | yes, when duration is missing or `N/A` |

If ffmpeg or ffprobe is not installed, `summary.vision.clips` is an empty array and `summary.warnings` includes `ffmpeg is not installed; clip frames were not sampled`. Thumbnails are 160 by 90 PNG files named `trips/{trip_id}/thumbs/{clip_id}-{frame_index}.png`. A thumbnail that cannot be written adds a warning and does not remove the frame label.

## Sequence summary

Stored on `summary.sequence`. Individual window labels are not written to their own file.

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `window_count` | integer | Number of 8-sample windows classified. Zero when the track has fewer than 8 samples. | windows | no |
| `labels` | object | Count of windows for each sequence label that occurred: `cruise`, `accel`, `brake`, `turn`, `stop`. | windows | no, may be empty |
| `backend` | string | `cpu`, `cuda`, or `mps`. | none | omitted when `window_count` is 0 |

Windows advance by 4 samples. The event time and place are the last sample of the window. The model input is speed, acceleration, yaw rate, lateral acceleration, heading change, and a constant. Missing acceleration, yaw rate, or lateral acceleration is treated as 0 inside the model. That substitution is not written back to `samples.json`.

## Vision summary

Stored on `summary.vision`.

| Field | Type | Meaning | Null |
| --- | --- | --- | --- |
| `clips` | array of object | One vision clip row per loaded clip, or an empty array when ffmpeg is missing. | no |
| `backend` | string | `cpu`, `cuda`, or `mps`. | omitted when ffmpeg is missing |
| `warnings` | array of string | Vision warnings. Also copied onto `summary.warnings`. | omitted when ffmpeg is missing |

## Summary

`summary.json`:

| Field | Type | Meaning | Null | Source |
| --- | --- | --- | --- | --- |
| `trip_id` | string | Trip identifier. | no | Loaded trip. |
| `layout` | string | `home_server`, `phone`, or `trip_folder`. | no | Trip path. |
| `device` | object | Compute device used for this analysis. | no | Device selection. |
| `device.name` | string | `cpu`, `cuda`, or `mps`. | no | Device selection. |
| `device.backend` | string | Same value as `device.name`. | no | Device selection. |
| `device.detail` | string | Why that device was chosen. May include a local GPU product name. It is not a network address. | no | Device selection. |
| `metrics` | object | The metrics object. | no | Track, clips, trip record. |
| `event_count` | integer | Number of events written for the trip, including sequence and vision events. | no | Event list. |
| `sequence` | object | Sequence summary. | no | Track-window model. |
| `vision` | object | Vision summary. | no | Frame model. |
| `warnings` | array of string | Load warnings plus vision warnings. | no, may be empty | Ingest and vision. |
| `limits` | array of string | Fixed statements of what the setup cannot know. | no | Analysis package. |

`show` prints this summary.

## Track GeoJSON

`track.geojson`:

| Field | Type | Meaning | Null |
| --- | --- | --- | --- |
| `type` | string | `FeatureCollection`. | no |
| `features` | array | One feature. | no |
| `features[0].type` | string | `Feature`. | no |
| `features[0].properties.kind` | string | `track`. | no |
| `features[0].geometry.type` | string | `LineString`. | no |
| `features[0].geometry.coordinates` | array of `[lon, lat]` | One pair per sample, in time order. GeoJSON order is longitude, then latitude. Values are the unrounded sample coordinates. | no, may be empty |

## Index

`index.json`:

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `trip_count` | integer | Summaries included in this index. | trips | no |
| `distance_km` | number | Sum of trip `distance_km`, treating a missing value as 0. | kilometers | no |
| `duration_s` | number | Sum of trip `duration_s`, treating a missing value as 0. | seconds | no |
| `event_count` | integer | Sum of trip `event_count`. | events | no |
| `trips` | array of object | One row per analyzed trip. | none | no, may be empty |
| `trips[].trip_id` | string | Trip identifier. | none | no |
| `trips[].started_at` | string | Metric start time. | UTC time | yes |
| `trips[].distance_km` | number | Trip distance. | kilometers | yes |
| `trips[].duration_s` | number | Trip duration. | seconds | yes |
| `trips[].max_speed_mps` | number | Trip maximum speed. | m/s | yes |
| `trips[].event_count` | integer | Trip event count. | events | yes |
| `trips[].report` | string | Relative path `trips/{trip_id}/report.html`. | none | no |

The home watcher rebuilds the index from every `trips/*/summary.json` under the output directory. A one-shot `analyze` writes the index from the trips analyzed in that command only.

## Review files

| Path | Contents |
| --- | --- |
| `index.html` | Trip table: id, start, kilometers, seconds, max m/s, event count. Links to each `report.html`. |
| `trips/{trip_id}/report.html` | Track sketch, speed bars, metric table, event table, thumbnails, warnings, and limits. |
| `trips/{trip_id}/thumbs/{clip_id}-{n}.png` | Sampled frame. |

The HTML pages are a view of the JSON. They do not add fields. The trip page prints nested metric objects as JSON text, and it omits `speed_histogram_mps`, `light`, `motion`, `bounds`, `start`, and `end` from the metric table. Those values remain in `metrics.json`.

## Watcher state

The watcher writes `state.json` in the output directory after each pass.

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `trips` | object | Map of trip id to the last state written for that trip. | none | no, may be empty |
| `trips.{trip_id}.status` | string | `waiting`, `analyzed`, or `failed`. | none | no |
| `trips.{trip_id}.detail` | string | Readiness reason, `unchanged` is not stored here, the readiness reason after analysis, or the exception text. | none | no |
| `trips.{trip_id}.fingerprint` | string | SHA-256 hex of each relative file path, size, and whole-second mtime under the trip folder. | hex | no |
| `trips.{trip_id}.event_count` | integer | Event count from the last successful analysis. | events | omitted unless the last pass analyzed the trip |
| `trips.{trip_id}.distance_km` | number | Distance from the last successful analysis. | kilometers | omitted unless the last pass analyzed the trip; may be null if metrics had no distance |
| `device` | object | Device selected at the end of the pass. | none | omitted until the first completed pass |
| `device.backend` | string | `cpu`, `cuda`, or `mps`. | none | no when `device` is present |
| `device.detail` | string | Device detail string. | none | no when `device` is present |
| `updated_at` | string | Pass completion time in UTC. | `YYYY-MM-DDTHH:MM:SSZ` | omitted until the first completed pass |

A trip that was already `analyzed` and whose fingerprint has not changed is left as previously stored. The pass result for that trip is still `analyzed` with detail `unchanged`.

`watcher.pid` contains the watcher process id and a newline. It is removed when `home start` exits.

## Watcher status

`home status` prints this object. It does not require the watcher to be running.

| Field | Type | Meaning | Units | Null |
| --- | --- | --- | --- | --- |
| `running` | boolean | True when `watcher.pid` names a process that still exists. | none | no |
| `pid` | integer | Process id from `watcher.pid`. | none | yes, when the pid file is missing or not an integer |
| `device.backend` | string | Device this process would use now. | none | no |
| `device.detail` | string | Why that device was chosen. | none | no |
| `storage_root` | string | Absolute storage root from the local config. | path | no |
| `output_dir` | string | Absolute analysis output directory. | path | no |
| `review` | string | Review URL, `http://{review_host}:{review_port}/index.html`. | URL | no |
| `review_file` | string | Absolute path of `index.html` in the output directory. The file may not exist yet. | path | no |
| `counts.waiting` | integer | Trips whose stored status is `waiting`. | trips | no |
| `counts.analyzed` | integer | Trips whose stored status is `analyzed`. | trips | no |
| `counts.failed` | integer | Trips whose stored status is `failed`. | trips | no |
| `trips` | object | The `trips` map from `state.json`. Empty if the watcher has not written state. | none | no |

`counts` starts with those three keys. An unexpected status string would add another key.

## Pass result

`home once` and `home rerun` print an array. `home start` prints one line per trip whose status is not `analyzed` with detail `unchanged`.

| Field | Type | Meaning | Null |
| --- | --- | --- | --- |
| `trip_id` | string | Trip folder name. | no |
| `status` | string | `waiting`, `analyzed`, or `failed`. | no |
| `detail` | string | Readiness reason, `unchanged`, or the failure text. | no |

## Local config

`home init` writes `config.toml` in the chosen directory if that file does not already exist. Relative paths are resolved from the process working directory, not from the config file's directory. The file is local. Do not commit it after it names real paths.

| Field | Type | Meaning | Default |
| --- | --- | --- | --- |
| `storage_root` | string | Directory the ingest server writes. | `server/local/data` |
| `output_dir` | string | Private analysis output. | `analysis/local/out` |
| `archive_key` | string | File containing the 32-byte archive key, raw or 64 hex characters. | `analysis/local/archive.key` |
| `storage_key` | string | File containing the home-server storage key. If the file is absent, server-wrapped objects are not opened. | `server/local/storage.key` |
| `device` | string | `auto`, `cpu`, `cuda`, or `mps`. | `auto` |
| `frames` | integer | Frames sampled from each clip. | `6` |
| `poll_seconds` | number | Seconds between watcher passes. | `5` |
| `review_host` | string | Must be `127.0.0.1`, `::1`, or `localhost`. | `127.0.0.1` |
| `review_port` | integer | Local review port. | `8765` |

`SKYCAR_ANALYSIS_CONFIG` is used when a home command is given no `--config` and the default path is not the one in effect. The CLI default is `analysis/local/config.toml`.

## Commands

Every command is `python3 -m skycar_analysis` with `PYTHONPATH=analysis`, run from the repository root unless a path says otherwise. Success exits 0. The failures below exit 2 unless noted.

### `analyze`

```bash
python3 -m skycar_analysis analyze ROOT -o OUTPUT [--archive-key FILE] [--storage-key FILE] [--device auto|cpu|cuda|mps] [--frames N]
```

| Input | Meaning |
| --- | --- |
| `ROOT` | Phone archive, home-server root, or one trip folder. |
| `-o`, `--output` | Private output folder. Created if needed. |
| `--archive-key` | Archive key file. If omitted and `ROOT` contains a `.sealed` file, analysis tries `SKYCAR_ARCHIVE_KEY`. A missing key then becomes a warning, and the command still exits 0. |
| `--storage-key` | Storage key file. If omitted, `SKYCAR_STORAGE_KEY` is used when set. |
| `--device` | Default `auto`. The command passes this value into device selection. |
| `--frames` | Frames per clip. Default 6. |

Output: one line per trip, then `review` and the `index.html` path. Writes the review files described above.

| Error | Exit |
| --- | --- |
| `--archive-key` was given and the key file cannot be read | 2, message on stderr |
| `--storage-key` was given and the key file cannot be read | 2, message on stderr |
| No `trip.json` under `ROOT` | 2, `no trip.json found under ...` |
| A trip fails while loading or analyzing | Not caught. The process exits non-zero with a traceback. |

### `show`

```bash
python3 -m skycar_analysis show OUTPUT [--trip TRIP_ID]
```

Prints `trips/{trip_id}/summary.json`. If `--trip` is omitted, the first trip in `index.json` is used.

| Error | Exit |
| --- | --- |
| `index.json` is missing | 2, `run analyze first` |
| The index has no trips and `--trip` was omitted | 2, `no trips in index` |
| The summary file is missing | Not caught. Non-zero exit. |

### `serve`

```bash
python3 -m skycar_analysis serve OUTPUT [--port 8765]
```

Serves `OUTPUT` on `127.0.0.1` only. Prints the review URL. Runs until interrupted, then prints `stopped` and exits 0.

### `fixture`

```bash
python3 -m skycar_analysis fixture ROOT [--sealed] [--archive-key FILE]
```

Writes a synthetic trip with fictional coordinates and a short generated clip. Prints the trip directory. `--sealed` requires `--archive-key`. Without the key, the command exits 2 and prints `--sealed needs --archive-key`.

### `device`

```bash
python3 -m skycar_analysis device [--device auto|cpu|cuda|mps]
```

Prints `{"name", "backend", "detail"}`. A requested GPU that is not visible falls back to CPU and still exits 0. The detail string says why. `SKYCAR_DEVICE` is read only when device selection is called with no preference. The `analyze`, `device`, and home commands pass an explicit preference, so they follow `--device` or the config `device` field.

### `home init`

```bash
python3 -m skycar_analysis home init [--dir analysis/local]
```

Creates the directory, writes `config.toml` if needed, creates `out`, and prints the config path. It does not create the key files.

### `home start`

```bash
python3 -m skycar_analysis home start [--config analysis/local/config.toml]
```

Requires the archive key file. Starts the local review server, writes `watcher.pid`, and analyzes ready trips until SIGINT or SIGTERM. Prints `watching` and the storage root, then the review URL.

| Error | Exit |
| --- | --- |
| Config file missing | 2 |
| Archive key file missing | 2, `archive key file is missing` |
| `review_host` is not localhost | Process exits with `review_host must stay on localhost` |
| Review port already in use | Not caught. Non-zero exit. |

### `home once`

```bash
python3 -m skycar_analysis home once [--config analysis/local/config.toml]
```

Analyzes ready trips once and prints the pass-result array. A missing storage root yields an empty array. A missing archive key exits 2.

### `home rerun`

```bash
python3 -m skycar_analysis home rerun TRIP_ID [--config analysis/local/config.toml]
```

Analyzes that trip again even if the fingerprint is unchanged. The trip id match ignores case. Other trips are not visited. Prints the pass-result array, which is empty if no folder name matches.

### `home status`

```bash
python3 -m skycar_analysis home status [--config analysis/local/config.toml]
```

Prints the watcher status object. A missing config exits 2.

### `home open`

```bash
python3 -m skycar_analysis home open [--config analysis/local/config.toml]
```

Prints the absolute `index.html` path. It does not open a browser. If that file does not exist, the command exits 2 and prints `no review output yet`.

## Local HTTP review

`serve` and `home start` publish the output directory as static files. There is no separate JSON API. The JSON files are available at the same paths they have on disk.

Both servers accept GET and HEAD. `serve` binds `127.0.0.1`. `home start` binds the configured review host, which must be localhost. Neither server requires a password. Anyone who can open a connection to that localhost port can read the review output, so the port must stay on the machine.

| Method | Path | Response |
| --- | --- | --- |
| GET | `/` | Directory listing or `index.html`, depending on the server default for a directory that contains `index.html`. Prefer `/index.html`. |
| GET | `/index.html` | Review index page. |
| GET | `/index.json` | Index object. |
| GET | `/trips/{trip_id}/report.html` | Trip review page. |
| GET | `/trips/{trip_id}/summary.json` | Summary object. |
| GET | `/trips/{trip_id}/metrics.json` | Metrics object. |
| GET | `/trips/{trip_id}/events.json` | Event array. |
| GET | `/trips/{trip_id}/samples.json` | Sample array. |
| GET | `/trips/{trip_id}/track.geojson` | Track GeoJSON. |
| GET | `/trips/{trip_id}/thumbs/{clip_id}-{n}.png` | Frame thumbnail. |
| GET | `/state.json` | Watcher state, when the watcher has written it. |
| GET | any other file under the output directory | That file, if it exists. |
| HEAD | same paths | Headers only. |

| Condition | Status |
| --- | --- |
| File exists | 200 |
| Path is missing | 404 |
| Method other than GET or HEAD | 501 from the Python static handler |

`home start` does not log each request. `serve` logs each request to stderr with the prefix `local review:`.

The watcher keeps serving the previous files while a new pass runs. A request during a write can see a partial file. The next request sees the finished file.

## Warnings

Load warnings are strings. They include a skipped track point, a skipped event, an unreadable clip sidecar, an unreadable GPX file, a sealed or server-wrapped file that could not be opened, a `.capture` file, `no track points were loaded`, and `no clips were found`. Vision warnings include a missing ffmpeg install and a thumbnail that could not be written.

A warning does not by itself fail `analyze` or a watcher pass. A watcher pass fails only when loading or analysis raises.

## Output privacy

The output folder contains coordinates, event times, and frame thumbnails. Keep it off the public repository, off Apple Photos, and off Google Photos. Do not publish the review port beyond localhost.
