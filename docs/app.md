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
2. Request Camera, then Location When In Use, then Local Network. Microphone is requested only if the user later turns cabin audio on, and only with the CarPlay warning.
3. Pair the home server, or skip and pair later. Skipping still allows recording.
4. Run a parked test clip so the camera permission and storage path are proven before the first drive.

## Record

Parked state:

- Live rear-camera preview, landscape.
- Horizon guide and a "window clear" check: if the image is mostly dark or the dock edge is visible, say so before the trip.
- Storage remaining, estimated minutes at the current quality.
- Server reachability: Home reachable / Queued only / Not paired.
- Start trip.

Recording state:

- Dimmed preview, elapsed time, GPS lock, segment count.
- Large Lock incident control.
- Stop, which asks for confirmation so a bump does not end the trip.
- If the camera is interrupted, a full-screen parked message: recording paused, track may still be logging, tap to resume when safe. The app must not tell a moving driver to handle the phone. The message is for the next parked moment; while interrupted, the Live Activity reads "Recording paused".

End of trip:

- Summary: duration, distance, clip count, locked incidents, queue size.
- If the home server is reachable, upload starts immediately.
- If not, the summary says the trip is stored on the phone and will upload on the home path.

## Trips

List, newest first:

- Date, duration, distance, upload state, lock badge.
- Filter: all, not uploaded, incidents.

Trip detail:

- Map polyline from the track.
- Clip list with start time, duration, size, lock, upload state.
- Playback of a local clip, or of the server copy if the local file was already cleared.
- Gap markers where video stopped and the track continued.
- Export a clip or the GPX track through the share sheet. Export is explicit; it is not an upload.

## Uploads

- Queue depth, bytes remaining, current file, throughput.
- Path: home Wi-Fi, trusted VPN, or none.
- Policy reminder: cellular upload is off unless enabled in Settings.
- Per-item state: queued, hashing, uploading, verifying, stored, failed.
- Retry failed, pause, resume.
- Last integrity error, with the clip id, if a hash did not match.

## Settings

- Home server URL. No default secret. Example placeholder only: `https://skycar.home.arpa`.
- Pair / unpair this phone.
- Trusted path: home endpoint only (default), or also a user-entered VPN endpoint.
- Allow cellular upload: off.
- Video quality: 1080p HEVC default, 4K optional.
- Segment length: 60 s default.
- Cabin audio: off. Disabled while CarPlay is connected even if the user turns it on.
- Phone storage floor and "delete local copy after verified upload".
- Keep locked clips on phone.
- Location: When In Use, with an explanation of Always if background track continuation is wanted.
- About: app version, device id, last successful sync.

## Drive flow

```
Park → dock phone → unlock → open Skycar → start trip
     → leave phone on Skycar, dimmed
     → use CarPlay for navigation and audio
Park → stop trip → review summary → leave phone queued
Home path available → open app or let a started background transfer finish
     → server verifies hashes → optional local cleanup
```

Shortcuts can open Skycar when CarPlay connects. The driver still starts the trip while parked. The app does not start the camera from the background.

## Permissions and failure states

| Condition | UI |
| --- | --- |
| Camera denied | Record tab blocked, link to Settings |
| Location denied | Recording allowed, track marked unavailable |
| Local Network denied | Recording allowed, uploads blocked with explanation |
| Storage below floor | Refuse to start; offer to delete uploaded clips |
| Thermal pressure | Drop preview brightness, keep writing if the session is still running; if the session stops, mark a gap |
| Server auth failure | Stop the queue, keep files, ask to pair again |
