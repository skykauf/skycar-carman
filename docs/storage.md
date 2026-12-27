# Storage destinations and local deletion

A trip can upload to the home server, to a cloud destination, or to both. Local files are deleted only after every destination selected for that trip has confirmed the upload.

## Destination model

The app has a destination list. Each destination is one plugin with the same contract:

| Method | Meaning |
| --- | --- |
| `probe` | Destination is reachable and credentials still work |
| `begin` | Create or resume an upload for one sealed object |
| `put` | Send bytes from the last confirmed offset |
| `complete` | Destination confirms stored hash and size |
| `receipt` | Durable proof: destination id, object id, ciphertext SHA-256, stored time |

Built-in destination kinds:

| Kind | Where it stores | Reachable when | Credentials live |
| --- | --- | --- | --- |
| `home` | Owner's Skycar server | LAN or overlay path answers and the TLS pin matches | Device key and token in the phone Keychain. Server keys stay on the server host. |
| `s3` | S3-compatible bucket | Internet path to the provider | Access key in the phone Keychain, or on the home server if replication is enabled |
| `drive` | A cloud drive API that stores files, such as a personal object folder | Internet path to the provider | OAuth refresh token in the phone Keychain, or on the home server |

Apple Photos and Google Photos are not destination kinds. A drive destination stores opaque files in a folder the owner chooses. It does not create photo-library assets.

The owner picks a trip policy:

- Home only. Default.
- Cloud only.
- Home and cloud. Both must confirm.

A destination that is configured but unreachable leaves the trip queued for that destination. Other destinations can still complete.

## Two ways to reach the cloud

**Phone direct.** The phone uploads sealed objects to the cloud destination when that destination's network policy allows it. Default network policy is Wi-Fi only. This works when the home server is offline.

**Server replication.** The phone uploads only to the home server. The home server, which may have outbound internet even when the phone is back on cellular, copies sealed objects to the cloud destination. The phone deletes locally after the home server confirms both its own store and the cloud receipt. Until the server reports the cloud copy, the phone keeps the file if the trip policy is home and cloud.

Replication credentials stay on the server host. The phone never downloads them.

## Credentials

Credentials are entered on the phone or on the server at setup. They are not compiled into the app and not committed.

- Home pairing material: phone Keychain.
- Cloud keys for phone-direct upload: phone Keychain, `AfterFirstUnlockThisDeviceOnly`.
- Cloud keys for server replication: server config outside the repo, readable only by the service user.
- The public repo may name a destination kind. It may not contain a real bucket, account, token, or endpoint secret.

Revoking a cloud token marks that destination failed. Local files stay until a working credential produces a new receipt, or the owner removes that destination from the policy.

## Per-destination success

An object is confirmed at a destination only when `complete` returns a receipt whose SHA-256 matches the local ciphertext hash.

A trip is confirmed at a destination only when the manifest, every clip, every track chunk, and the event batch each have a matching receipt.

Partial success is visible on the Uploads screen: home stored, cloud pending, or the reverse. The phone does not treat the trip as finished while any required destination is pending or failed.

## Delete after confirmed upload

When a clip's required destinations have all confirmed, the app deletes that clip's local ciphertext, the local plaintext capture file if one still exists, and the wrapped content key for the local copy. The trip index keeps the receipts and the fact that the clip was archived.

When every object in a trip is deleted locally, the trip detail no longer offers local playback. Playback after that point uses a destination copy, which requires the archive key on the phone.

Deletion is the default and is not optional for confirmed uploads. A failed or partial upload leaves the local file in place.

If local delete fails, the clip stays marked `delete_pending` and the app retries. It does not upload again unless the receipt is missing.

Locked incident clips follow the same delete rule after confirmation. The lock is preserved in the destination metadata so retention there can keep the incident longer. See [home-server.md](home-server.md).

## App-private capture, not the photo library

`AVCaptureMovieFileOutput` writes to a file URL the app chooses. Skycar chooses a URL inside its container, under Application Support, with backup excluded.

The app does not:

- Request Photo Library permission
- Include `NSPhotoLibraryUsageDescription` or `NSPhotoLibraryAddUsageDescription`
- Call `PHPhotoLibrary`, `PHAssetCreationRequest`, or `UISaveVideoAtPathToSavedPhotosAlbum`
- Write clips into a shared app group that a photo extension can read
- Enable iCloud Photos import of the capture directory

Because the files never enter the photo library, they do not appear in Apple Photos and they are not uploaded by iCloud Photos. The same rule covers Google Photos: Skycar never writes to a camera roll or a media collection that Google Photos would back up. An explicit user export through the share sheet is a separate action, available only while the local file still exists, and it is not part of upload.

Capture files are excluded from device backups (`isExcludedFromBackup`) so a phone backup does not become a second footage archive. After confirmed upload, the local files are removed, so they are not waiting on the phone for a later library import.

## Local layout

```
Application Support/Skycar/
  trips/{trip_id}/
    trip.json
    events.jsonl
    tracks/{chunk_id}.sealed
    clips/{clip_id}.sealed
    clips/{clip_id}.capture   # removed once the sealed object exists
  queue.json
```

The `.capture` file is the raw recorder output. As soon as the segment finalizes, the app seals it, writes `.sealed`, and deletes `.capture`. Upload reads the sealed file. The recorder never opens the photo library.
