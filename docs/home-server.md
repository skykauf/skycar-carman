# Home server

The home server is one archive destination. The phone records offline and syncs when it can reach this server on a private path. The API contract is [`server/openapi.yaml`](../server/openapi.yaml). Security details are in [security.md](security.md). Other destinations are in [storage.md](storage.md). This repository does not contain tokens, certificates, keys, or a real server address.

## Recommended stack

A small service the owner runs at home:

- TLS 1.3 only, on the LAN, on a Tailscale-style overlay, or on both
- SQLite index
- Filesystem object store holding client-sealed objects
- Server storage key and TLS private key created at install, kept outside git
- One-time pairing codes shown locally, kept outside git

Any language is fine. The contract matters more than the stack. Until the user picks a host, assume an always-on machine on the home LAN, for example a NAS or a mini PC, listening only on private interfaces.

A placeholder name for docs is `https://skycar.home.arpa`. The real name or address is entered on the phone at pairing and is not committed. Do not publish the ingest port to the public internet.

## Private reachability

The server may be unreachable from the public internet. Upload still works:

1. At home, the phone joins home Wi-Fi and opens TLS to the LAN endpoint.
2. Away from home, if the owner enabled the overlay, the phone reaches the same server through that overlay. The ingest port stays unpublished.
3. If neither path answers, the home queue waits. A cloud destination can still proceed on its own path.

The phone pins the server public key at pairing. A health probe carries no credentials and no footage.

## Auth

1. Install generates a server TLS identity and shows one-time pairing codes on the local console.
2. The phone, on the private path, creates a device signing key and sends the pairing code, `device_id`, and public key.
3. The server binds the public key to the device.
4. Later requests use a short-lived access token plus a device signature, timestamp, and nonce. See [security.md](security.md).
5. Unpair or a lost phone revokes the device key. Outstanding tokens are rejected.

Admin actions (retention, revoke, disk status) use a separate admin credential, also outside git.

No shared password is baked into the app binary. A bearer token alone is not sufficient for ingest.

## Ingest API

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/v1/pair` | Bind a device public key using a one-time pairing code |
| `POST` | `/v1/session` | Signed challenge; returns a short-lived access token |
| `GET` | `/v1/health` | Reachability probe. No auth. Returns `{ "ok": true }` only. TLS still required. |
| `PUT` | `/v1/trips/{trip_id}` | Upsert trip metadata |
| `PUT` | `/v1/trips/{trip_id}/manifest` | Declare expected hashes |
| `POST` | `/v1/uploads` | Create or resume an upload session |
| `HEAD` | `/v1/uploads/{upload_id}` | Return `Upload-Offset` and length |
| `PATCH` | `/v1/uploads/{upload_id}` | Append bytes at `Upload-Offset` |
| `POST` | `/v1/uploads/{upload_id}/complete` | Server hashes the object and accepts or rejects |
| `PUT` | `/v1/trips/{trip_id}/events` | Idempotent event batch |
| `GET` | `/v1/trips` | List trips for this device |
| `GET` | `/v1/trips/{trip_id}` | Trip detail and object states |
| `GET` | `/v1/objects/{object_id}` | Client-sealed bytes for destination playback after local deletion |

Upload rules:

- Every mutating call requires TLS, a valid access token, and a fresh device signature. Replayed nonces and stale timestamps are rejected.
- Client sends ciphertext `sha256`, `byte_size`, `object_kind`, and `object_id` when creating the session. The body is already sealed; the server does not need the archive key.
- If the server already holds that hash for that object, it returns `stored` and the phone skips the bytes.
- `PATCH` requires the current offset. A mismatch returns the server offset so the phone can resume.
- `complete` recomputes SHA-256 of the stored ciphertext. Mismatch deletes the partial object and returns an error. The phone retries from offset 0.
- A successful `complete` returns a receipt. The phone deletes the local object only after every required destination has issued a matching receipt.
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
      clips/{clip_id}.sealed
      clips/{clip_id}.json
  tmp/{upload_id}.part
```

Objects on disk are the sealed ciphertext uploaded by the phone. The server storage key encrypts the data volume or the object directory as a second layer. Partial uploads live in `tmp/` and move into place only after the hash matches. The server never serves `tmp/`. Plain `.mp4` files are not the stored form.

## Retention

Defaults, all configurable on the server:

- Normal clips: 30 days or until the volume exceeds a quota, whichever comes first. Oldest unlocked clips go first.
- Locked incident clips: 180 days, and they are skipped by quota eviction until that age.
- Tracks and events: kept as long as any clip from the trip remains, and at least 30 days.
- Phone-side retention is independent. After every required destination confirms, the phone deletes the local copy even though the server still holds the sealed object.

Deletion writes a tombstone in the index so a phone that retries an old object does not silently recreate a clip the owner deleted, unless the phone still has the bytes and the user asks to upload again.

## Off-network sync

The phone queue is specified in [architecture.md](architecture.md). Server-side expectations:

- The server may be unreachable for days. It does not need a push channel to the car.
- Resume must work after the phone changes networks.
- Integrity is the hash, not the byte count alone.
- The health endpoint is cheap and unauthenticated so the phone can probe without sending a device key to a stranger network. It reveals only that a Skycar server answered. The probe still uses TLS.
- If health succeeds on an unexpected network, upload still requires the device signature and the pinned server key. A lookalike health response cannot pull footage.

## Sync trigger on the phone

1. Trip ends or app opens.
2. If the queue is empty, stop.
3. Probe `GET /v1/health` on the configured private endpoint over TLS.
4. If the probe or the pin check fails, leave the home queue alone.
5. If the probe succeeds, upload manifests, events, track chunks, then clips. Locked clips first.
6. Use a background URLSession so a transfer can continue after the screen locks, with cellular disabled by default.
7. On each `complete` success, record the receipt. Delete the local object only when every required destination has a matching receipt.

Home Wi-Fi is the usual path because that is where the LAN server answers. Another private path is an overlay that makes the same endpoint reachable without publishing it. Cellular in the car is not a path.

If the trip policy also includes a cloud destination, that destination has its own queue and receipt. Home confirmation alone does not delete the local file when cloud confirmation is still required.

## What not to put in this repo

- Device private keys, access tokens, pairing codes, admin passwords, recovery phrases
- Archive keys, content keys, server storage keys, TLS private keys, certificate files
- Cloud credentials
- A real home IP, hostname, Tailscale node key, or Wi-Fi password
- Captured footage

Use environment variables or a local config file that is gitignored when implementation starts. The repository stays public; secrets stay off it.

Driving analysis and the review web app read the stored archive on this machine. They do not add a public ingest port. See [analysis.md](analysis.md) and [analysis-web.md](analysis-web.md).
