# Home server

The home server is the archive. The phone records offline and syncs when it can reach this server on a trusted path. The API contract is [`server/openapi.yaml`](../server/openapi.yaml). This repository does not contain tokens, certificates, or a real server address.

## Recommended stack

A small service the owner runs at home:

- HTTPS or LAN HTTP behind the owner's router
- SQLite index
- Filesystem object store
- One pairing secret created at install time, kept outside git

Any language is fine. The contract matters more than the stack. Until the user picks a host, assume a always-on machine on the home LAN, for example a NAS or a mini PC, listening on the local network only.

Suggested listen address for a first install: `https://skycar.home.arpa` or a Tailscale name. Do not publish the ingest port to the public internet.

## Auth

1. Install generates a server identity and a one-time pairing code. The code is shown on the server console or a local admin page, not committed.
2. The phone, on the home path, sends the pairing code and its `device_id`.
3. The server returns a device token. The phone stores it in the Keychain.
4. Every later request sends `Authorization: Bearer <device-token>`.
5. Unpair revokes the token. Lost phone: revoke on the server.

Admin actions (retention, revoke, disk status) use a separate admin credential, also outside git.

No shared password is baked into the app binary.

## Ingest API

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/v1/pair` | Exchange pairing code for a device token |
| `GET` | `/v1/health` | Reachability probe. No auth. Returns `{ "ok": true }` only. |
| `PUT` | `/v1/trips/{trip_id}` | Upsert trip metadata |
| `PUT` | `/v1/trips/{trip_id}/manifest` | Declare expected hashes |
| `POST` | `/v1/uploads` | Create or resume an upload session |
| `HEAD` | `/v1/uploads/{upload_id}` | Return `Upload-Offset` and length |
| `PATCH` | `/v1/uploads/{upload_id}` | Append bytes at `Upload-Offset` |
| `POST` | `/v1/uploads/{upload_id}/complete` | Server hashes the object and accepts or rejects |
| `PUT` | `/v1/trips/{trip_id}/events` | Idempotent event batch |
| `GET` | `/v1/trips` | List trips for this device |
| `GET` | `/v1/trips/{trip_id}` | Trip detail and object states |

Upload rules:

- Client sends `sha256`, `byte_size`, `object_kind`, and `object_id` when creating the session.
- If the server already holds that hash for that object, it returns `stored` and the phone skips the bytes.
- `PATCH` requires the current offset. A mismatch returns the server offset so the phone can resume.
- `complete` recomputes SHA-256. Mismatch deletes the partial object and returns an error. The phone retries from offset 0.
- All mutating calls are idempotent on object id plus hash.

## Storage layout

Root directory, configurable, not in the repo. Example: `/var/lib/skycar`.

```
/var/lib/skycar/
  index.sqlite
  devices/{device_id}/
    trips/{trip_id}/
      trip.json
      manifest.json
      events.jsonl
      tracks/{chunk_id}.json
      tracks/trip.gpx
      clips/{clip_id}.mp4
      clips/{clip_id}.json
  tmp/{upload_id}.part
```

Partial uploads live in `tmp/` and move into place only after the hash matches. The server never serves `tmp/`.

## Retention

Defaults, all configurable on the server:

- Normal clips: 30 days or until the volume exceeds a quota, whichever comes first. Oldest unlocked clips go first.
- Locked incident clips: 180 days, and they are skipped by quota eviction until that age.
- Tracks and events: kept as long as any clip from the trip remains, and at least 30 days.
- Phone-side retention is independent. The phone may delete a local copy after verified upload even though the server still holds it.

Deletion writes a tombstone in the index so a phone that retries an old object does not silently recreate a clip the owner deleted, unless the phone still has the bytes and the user asks to upload again.

## Off-network sync

The phone queue is specified in [architecture.md](architecture.md). Server-side expectations:

- The server may be unreachable for days. It does not need a push channel to the car.
- Resume must work after the phone changes networks.
- Integrity is the hash, not the byte count alone.
- The health endpoint is cheap and unauthenticated so the phone can probe without sending a token to a stranger network. It reveals only that a Skycar server answered.
- If health succeeds on an unexpected network, upload still requires the device token. A lookalike health response cannot pull footage without the token, and the phone should pin the server certificate or Tailscale identity when HTTPS is configured.

## Sync trigger on the phone

1. Trip ends or app opens.
2. If the queue is empty, stop.
3. Probe `GET /v1/health` on the configured endpoint.
4. If the probe fails, leave the queue alone.
5. If the probe succeeds, upload manifests, events, track chunks, then clips. Locked clips first.
6. Use a background URLSession so a transfer can continue after the screen locks, with cellular disabled by default.
7. On each `complete` success, mark the local object stored.

Home Wi-Fi is the usual path because that is where the LAN server answers. Another trusted path is a VPN that makes the same endpoint reachable. Cellular in the car is not a path.

## What not to put in this repo

- Device tokens, pairing codes, admin passwords
- Private keys or certificate files
- A real home IP, Tailscale node key, or Wi-Fi password
- Captured footage

Use environment variables or a local config file that is gitignored when implementation starts.
