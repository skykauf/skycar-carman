# App screens and flows

Skycar is an iPhone app. It is not a CarPlay app. The driver uses it while parked, leaves it in the foreground while driving, and uses it again after parking to review trips and watch uploads.

Platform reasons are in [ios-constraints.md](ios-constraints.md). The records behind these screens are in [data-model.md](data-model.md).

## Navigation

Four tabs, available when no trip is recording:

1. Record
2. Trips
3. Uploads
4. Settings

During a trip the Record screen takes the whole display, dimmed, with idle-timer disabled.

## First launch

1. Explain the companion flow in one screen: start while parked, keep Skycar open, navigate on CarPlay.
2. Request Camera, then Location When In Use, then Local Network. Do not request Photo Library access. Microphone is requested only if the user later turns cabin audio on, and only with the CarPlay warning.
3. Create the archive key, show the recovery phrase once, and pair the home server, add a cloud destination, or skip and configure destinations later. Skipping still allows recording.
4. Run a parked test clip so the camera permission and app-private storage path are proven before the first drive. Confirm the clip does not appear in Photos.

## Record

Parked state:

- Live rear-camera preview, landscape.
- Horizon guide and a "window clear" check: if the image is mostly dark or the dock edge is visible, say so before the trip.
- Storage remaining, estimated minutes at the current quality.
- Destination reachability for each configured destination: reachable, queued only, or not configured.
- Start trip.

Recording state:

- Dimmed preview, elapsed time, GPS lock, segment count.
- Large Lock incident control.
- Stop, which asks for confirmation so a bump does not end the trip.
- If the camera is interrupted, a full-screen parked message: recording paused, track may still be logging, tap to resume when safe. The app must not tell a moving driver to handle the phone. The message is for the next parked moment; while interrupted, the Live Activity reads "Recording paused".

End of trip:

- Summary: duration, distance, clip count, locked incidents, queue size.
- If a required destination is reachable, upload starts immediately.
- If not, the summary says the trip is stored only in Skycar on the phone and will upload when a required destination is reachable.
- The summary does not offer Save to Photos.

## Trips

List, newest first:

- Date, duration, distance, per-destination upload state, lock badge.
- Filter: all, not fully confirmed, incidents.
- A trip whose local files were deleted after confirmation stays in the list as archived.

Trip detail:

- Map polyline from the track.
- Clip list with start time, duration, size, lock, upload state.
- Playback of a local clip while it still exists, or of a destination copy after local deletion. Destination playback needs the archive key on this phone.
- Gap markers where video stopped and the track continued.
- Per-clip receipts for each required destination.
- Export a clip or the GPX track through the share sheet only while the local file still exists. Export is explicit. It is not an upload, and it is not an automatic save to Photos.

## Uploads

- Queue depth, bytes remaining, current file, throughput.
- Path per destination: home LAN, overlay, cloud Wi-Fi, or none.
- Policy reminder: cellular upload is off unless enabled for that destination.
- Per-item, per-destination state: queued, sealing, uploading, verifying, confirmed, failed, delete pending, deleted locally.
- Retry failed, pause, resume.
- Last integrity error, with the clip id, if a hash did not match.
- A clip is removed from the phone only after every required destination shows confirmed.

## Settings

- Destination policy: home only (default), cloud only, or home and cloud.
- Home server URL. No default secret. Example placeholder only: `https://skycar.home.arpa`.
- Pair / unpair this phone. Pairing records the TLS pin.
- Overlay path: off by default, or a user-entered private overlay endpoint.
- Cloud destination: provider kind, folder or bucket entered by the owner, credentials stored in the Keychain. Not a Photos destination.
- Allow cellular upload: off, per destination.
- Video quality: 1080p HEVC default, 4K optional.
- Segment length: 60 s default.
- Cabin audio: off. Disabled while CarPlay is connected even if the user turns it on.
- Phone storage floor. Confirmed uploads are deleted from the phone; this is not a toggle.
- Location: When In Use, with an explanation of Always if background track continuation is wanted.
- Recovery phrase: shown at setup, not stored in the trip list.
- About: app version, device id, last successful sync.

## Drive flow

```
Park → dock phone → unlock → open Skycar → start trip
     → leave phone on Skycar, dimmed
     → use CarPlay for navigation and audio
Park → stop trip → review summary → leave phone queued
Required destination reachable → open app or let a started background transfer finish
     → destination verifies ciphertext hashes → receipts stored
     → local clips deleted after every required destination confirms
```

Shortcuts can open Skycar when CarPlay connects. The driver still starts the trip while parked. The app does not start the camera from the background.

## Permissions and failure states

| Condition | UI |
| --- | --- |
| Camera denied | Record tab blocked, link to Settings |
| Location denied | Recording allowed, track marked unavailable |
| Local Network denied | Recording allowed, uploads blocked with explanation |
| Storage below floor | Refuse to start; confirmed clips should already be gone. Offer to retry failed deletes |
| Thermal pressure | Drop preview brightness, keep writing if the session is still running; if the session stops, mark a gap |
| Server auth or pin failure | Stop the home queue, keep files, ask to pair again |
| Cloud credential failure | Stop that destination, keep files, ask to re-enter credentials |
| Photo Library | Never requested. If a system prompt appears, treat it as a bug |
