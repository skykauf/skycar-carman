# System architecture

Skycar is a personal dashcam and trip tracker built around the phone the driver already plugs into the car. The phone records the road, logs the track, and later copies both to one or more destinations: the home server, a cloud provider, or both. Cellular upload from the car is off by default.

This document describes the pieces and the runtime behavior. Platform limits that force this shape are in [ios-constraints.md](ios-constraints.md). Transport, device auth, and encryption are in [security.md](security.md). Destinations and delete-after-upload are in [storage.md](storage.md).

## Pieces

| Piece | Role |
| --- | --- |
| iPhone | Camera, GPS, clip store, upload queue. Must stay unlocked with Skycar in the foreground for video. |
| Printed dock | Holds the phone in landscape, keeps the rear cameras clear, routes the USB-C cable, and stays easy to load and unload. |
| CarPlay | The car display stays on the driver's existing navigation and audio apps. Skycar does not take over CarPlay. |
| Skycar iOS app | Recording UI, trip history, upload status, settings, local queue. |
| Home server | Ingest API, durable storage, retention, integrity checks. Reachable on the home LAN or a Tailscale-style overlay. It does not need a public internet port. |
| Cloud destination | Optional second archive: S3-compatible storage or a cloud drive folder. Not Apple Photos and not Google Photos. |

```
  Car                                      Home / trusted path
  ┌─────────────┐   USB-C CarPlay+power    ┌──────────────────┐
  │ Car display │◄─────────────────────────│                  │
  │ Maps/audio  │                          │                  │
  └─────────────┘                          │                  │
  ┌─────────────┐   camera + GPS           │  Home server     │
  │ iPhone in   │──────────────────────────┤  ingest + store  │
  │ printed dock│   later, on home Wi-Fi   │                  │
  └─────────────┘   or Tailscale/VPN       └──────────────────┘
```

## Drive session

1. Driver seats the phone in the dock and plugs USB-C. Wired CarPlay is the default because it also powers the phone and keeps the radio load predictable. Wireless CarPlay is supported by the software; the dock then needs a separate power path or MagSafe puck, which this first mount does not include.
2. Driver opens Skycar, confirms the rear-camera preview, and starts the trip. The app disables the idle timer, dims the phone UI, and writes video in short segments.
3. CarPlay continues to show Maps or another entitled app on the car screen. The phone screen stays on Skycar. That split is the product: navigation on the car, camera on the phone.
4. GPS, speed, and heading are written beside the video as a track. If the camera is interrupted, the track can continue.
5. On park, the driver stops the trip or Skycar stops it after a stationary timeout. Segments are finalized, sealed, hashed, and queued. Nothing is deleted from the phone until every destination selected for that trip confirms a matching hash. After that confirmation, the local clip is deleted.

## Capture

- Rear camera, landscape, 1080p HEVC by default. 4K is a setting if storage and heat allow.
- Capture writes only into the app container. Clips are not saved to Apple Photos or Google Photos, and the app does not request photo-library access.
- Segment length default 60 seconds so a crash loses at most one segment.
- Loop recording on the phone: when free space drops below a floor, the oldest unlocked segments are removed. Locked incident clips are kept.
- Microphone is **off** while CarPlay is connected. Apple's CarPlay guide says recording is not supported while CarPlay is active, and a recording audio session can disturb car audio and the car's own voice input. Cabin audio may be enabled only when CarPlay is disconnected, and only as an explicit setting.
- Incident lock: a manual button, or an accelerometer spike, marks the current and previous segment as locked.

## Track

Each trip stores a time-ordered track: timestamp, latitude, longitude, speed, course, horizontal accuracy. The track is the durable record of where the car went even if video has gaps.

Location can continue after the app leaves the foreground if the user grants the needed Core Location authorization and the location background mode is on. Video cannot.

## Upload and no-network behavior

The car is treated as offline.

- Every finalized clip and track chunk is written locally first, then sealed with AES-256-GCM.
- The upload queue is durable across app restarts.
- Home-server upload starts only when the configured private endpoint answers over TLS 1.3 and the pin matches. That path is home Wi-Fi, a home Ethernet adapter, or a user-enabled overlay such as Tailscale.
- The home server can stay off the public internet. The phone uploads when it joins the same LAN or overlay. No port forward is required.
- A cloud destination can upload on ordinary Wi-Fi even if the home server is unreachable. Cellular upload stays off unless the owner enables it for that destination.
- Default policy: `allowsCellularAccess = false`. The phone does not push footage over cellular from the road.
- If a required destination is unreachable, files stay on the phone and the Upload screen shows queued bytes and the last error.
- When the path returns, uploads resume from the last acknowledged offset. The destination confirms the ciphertext SHA-256 before issuing a receipt.
- After every required destination confirms, the phone deletes the local clip. A partial upload keeps the local file.

A coffee-shop Wi-Fi network is not a home-server sync trigger unless the private endpoint actually answers there. Cloud destinations use their own probe. Reachability of the configured destination is the trigger.

## What the phone does when the network is absent

| Situation | Video | Track | Upload |
| --- | --- | --- | --- |
| Driving, no Wi-Fi, cellular available | Records if Skycar is foreground | Logs | Queued, not sent |
| Driving, airplane mode | Records if foreground | Logs if GPS available | Queued |
| Parked, still away from home | Idle | Stopped | Queued |
| Home Wi-Fi, app in background | No new video | No | Background URLSession may continue a transfer already started |
| Home Wi-Fi, app opened | No | No | Foreground sync drains the queue |
| Phone locked or Skycar backgrounded while driving | Recording stops; current segment is saved | May continue | Unchanged |

iOS will not keep a background URLSession alive forever, and a force-quit cancels it. The durable queue is the source of truth; opening the app at home finishes anything the background session did not.

## Trust boundaries

- Footage is personal. Destinations are the archive. The phone is a buffer until every required destination confirms, then the local copy is deleted.
- Home-server upload uses TLS 1.3, a pinned server identity, a device signing key, and replay protection. Details are in [security.md](security.md).
- Clips are encrypted in transit and stored encrypted at rest on the server and on cloud destinations.
- Credentials, keys, tokens, and real server addresses stay on the phone or the server host. This public repository does not contain them.
- The app never asks the driver to handle the phone once the trip is running. Start and framing happen while parked.
- Recordings never enter Apple Photos or Google Photos.
