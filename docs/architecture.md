# System architecture

Skycar is a personal dashcam and trip tracker built around the phone the driver already plugs into the car. The phone records the road, logs the track, and later copies both to a home server. Cellular upload from the car is optional and off by default.

This document describes the pieces and the runtime behavior. Platform limits that force this shape are in [ios-constraints.md](ios-constraints.md).

## Pieces

| Piece | Role |
| --- | --- |
| iPhone | Camera, GPS, clip store, upload queue. Must stay unlocked with Skycar in the foreground for video. |
| Printed dock | Holds the phone in landscape, keeps the rear cameras clear, routes the USB-C cable, and stays easy to load and unload. |
| CarPlay | The car display stays on the driver's existing navigation and audio apps. Skycar does not take over CarPlay. |
| Skycar iOS app | Recording UI, trip history, upload status, settings, local queue. |
| Home server | Ingest API, durable storage, retention, integrity checks. Runs on the home LAN or another trusted path the phone can reach without using the car's cellular link. |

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
5. On park, the driver stops the trip or Skycar stops it after a stationary timeout. Segments are finalized, hashed, and queued. Nothing is deleted from the phone until the server acknowledges a matching hash.

## Capture

- Rear camera, landscape, 1080p HEVC by default. 4K is a setting if storage and heat allow.
- Segment length default 60 seconds so a crash loses at most one segment.
- Loop recording on the phone: when free space drops below a floor, the oldest unlocked segments are removed. Locked incident clips are kept.
- Microphone is **off** while CarPlay is connected. Apple's CarPlay guide says recording is not supported while CarPlay is active, and a recording audio session can disturb car audio and the car's own voice input. Cabin audio may be enabled only when CarPlay is disconnected, and only as an explicit setting.
- Incident lock: a manual button, or an accelerometer spike, marks the current and previous segment as locked.

## Track

Each trip stores a time-ordered track: timestamp, latitude, longitude, speed, course, horizontal accuracy. The track is the durable record of where the car went even if video has gaps.

Location can continue after the app leaves the foreground if the user grants the needed Core Location authorization and the location background mode is on. Video cannot.

## Upload and no-network behavior

The car is treated as offline.

- Every finalized clip and track chunk is written locally first.
- The upload queue is durable across app restarts.
- Upload starts only when a configured home endpoint is reachable on a trusted path: home Wi-Fi, a home Ethernet adapter, or a user-enabled VPN/Tailscale path.
- Default policy: `allowsCellularAccess = false`. The phone does not push footage over cellular from the road.
- If the home server is unreachable, files stay on the phone and the Upload screen shows queued bytes and the last error.
- When the path returns, uploads resume from the last acknowledged offset. The server checks SHA-256 before marking an object stored.
- After a verified store, the phone may delete the local copy if the user left "free space after upload" on. Locked clips follow the same rule unless "keep locked clips on phone" is on.

Trusted path does not mean "any internet." A coffee-shop Wi-Fi network is not a sync trigger unless the home endpoint actually answers there, which it should not if the server is LAN-only. The phone probes the configured endpoint; reachability of that endpoint is the trigger.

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

- Footage is personal. The home server is the archive. The phone is a buffer.
- The server authenticates each device with a token created at pairing time. Tokens are not stored in this repository.
- LAN HTTP is acceptable only on a trusted home network. Prefer HTTPS with a locally trusted certificate, or reach the server through Tailscale.
- The app never asks the driver to handle the phone once the trip is running. Start and framing happen while parked.
