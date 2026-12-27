# iOS and CarPlay constraints

This is the feasibility boundary for a third-party iPhone dashcam that coexists with CarPlay. Sources are Apple's public CarPlay Developer Guide (October 2026), AVFoundation camera rules, Core Location background rules, and local-network privacy. Where a popular dashcam app appears to do more, treat that as unverified and design to the platform rule.

## CarPlay app categories

A CarPlay app needs an Apple-granted entitlement for one category. Categories cannot be combined, except EV charging with fueling.

| Category | What it is for | Can it be a dashcam UI on the car screen? |
| --- | --- | --- |
| Audio | Playback | No |
| Communication | Messaging / VoIP | No |
| Driving task | Short driving-related tasks on templates | No live camera. Templates only. Refresh limits apply. |
| EV charging / Fueling / Parking | Place information | No |
| Navigation | Turn-by-turn | No. Voice recording only with the voice-control template. |
| Public safety | Public-safety orgs | Not a personal product |
| Quick food ordering | Ordering | No |
| Video (iOS 27) | Video playback, parked, cars that support it | Playback, not capture |
| Voice-based conversational | Voice assistants | No |

There is no CarPlay camera, dashcam, or recording category. Custom real-time video on the CarPlay screen is not available to third-party apps. Driving-task apps are explicitly barred from custom maps and real-time video.

CarPlay guidelines also say a CarPlay app must not tell the driver to pick up the iPhone, and every CarPlay flow must work without touching the phone. A dashcam that needs the phone screen in the foreground cannot honestly be shipped as a CarPlay app.

Widgets and Live Activities from any app can appear on CarPlay Dashboard. They can show "Recording" or "Queued 1.2 GB". They cannot display the camera feed, and a widget whose job is "open the iPhone app" is considered non-functional in CarPlay.

## Recording while CarPlay is active

Apple's CarPlay Developer Guide, October 2026:

> In general, recording is not supported while in CarPlay. If your app has recording features, don't enable them when CarPlay is active. If you activate an audio session with recording enabled, it can affect audio playback from other sources and impact audio input for the car's own functions such as voice assistants and phone calls. While in CarPlay, configure audio sessions without recording features.
>
> An exception is for CarPlay navigation and voice-based conversational apps which use recording features for voice input. In these apps, recording features may be used, but only in conjunction with the voice control template.

Read that as a rule for apps that participate in CarPlay. Skycar should not request a CarPlay entitlement and should not present a CarPlay scene. Even then, microphone capture while CarPlay is connected is the risky part, because the car audio path is shared. The feasible default is video-only while CarPlay is connected.

## Camera, foreground, and lock

iOS prohibits camera use in the background. When the app leaves the foreground, `AVCaptureSession` is interrupted with `videoDeviceNotAvailableInBackground`. There is no camera background mode for a dashcam. The multitasking-camera entitlement is for specific video-calling cases, not for recording the road while another app is in front.

Consequences:

- Skycar must stay the foreground app on the **phone** for the whole recording.
- Locking the phone stops the camera. `isIdleTimerDisabled` prevents auto-lock; it does not survive a manual lock.
- Opening Maps, the Home Screen, or Control Center on the phone stops the camera. Navigation belongs on the CarPlay display, not on the phone.
- A black cover or dimmed preview is allowed only while Skycar remains foreground and the phone stays unlocked.
- Picture-in-Picture camera capture is not a supported dashcam path. Do not design around it.
- Phone calls and other camera clients interrupt the session. The current segment should finalize; a new segment can start when the camera returns and Skycar is foreground again.

## What a third-party app can and cannot do

| Goal | Feasible? | Notes |
| --- | --- | --- |
| Record the road on the phone while CarPlay shows navigation | Yes, with a companion flow | Phone stays unlocked, Skycar stays foreground, screen may dim. Car screen is independent. |
| Show the dashcam preview on the CarPlay display | No | No category or template for live capture. |
| Start recording from a CarPlay button inside Skycar | No, not as designed | Would require a CarPlay entitlement Skycar should not hold, and CarPlay flows cannot depend on the phone. |
| Auto-start camera when the cable is plugged, phone locked | No | Camera cannot start in the background. |
| Detect CarPlay connection and prompt the driver | Yes, while parked | Use the parked moment. Do not instruct phone handling while driving. |
| Keep GPS track if video stops | Yes | Location background modes and authorization. |
| Record microphone while CarPlay plays music | Fragile / avoid | Guide discourages recording during CarPlay. Default mic off. |
| Upload over cellular from the car | Technically possible, product-off | User asked for home sync, not in-car cellular. |
| Upload on home Wi-Fi after the drive | Yes | Foreground first sync; background URLSession for transfers already started. |
| Reach a LAN server | Yes, after Local Network permission | Permission must be granted in the foreground. |
| Read the home Wi-Fi SSID to decide "I am home" | Unreliable | SSID access is restricted. Probe the server instead. |
| Continue upload after force-quit | No | Queue remains; user must reopen the app. |

## Background location

Track logging is the part that can outlive the camera.

- Request When In Use first. Always is justified only if the product must continue a trip after the driver leaves the app; ask later, in context.
- `UIBackgroundModes` includes `location` if updates must continue in the background.
- With When In Use, hold a `CLBackgroundActivitySession` so updates continue and the system shows the location indicator.
- With Always, background updates can continue without that session. Always is a higher privacy grant; the first version can ship with When In Use plus a Live Activity for the active trip.
- A Live Activity can keep a trip visible and can appear on CarPlay Dashboard.

If the camera stops and location continues, the trip record marks a video gap. The track is still uploaded.

## Local network and background transfer

- Declare `NSLocalNetworkUsageDescription` and `NSBonjourServices` if the app browses for the server.
- The first local-network access must happen in the foreground. If the privilege is still undetermined and the app is in the background, iOS denies the connection and does not show the prompt.
- Use a background `URLSession` for clip upload. Set `allowsCellularAccess = false` unless the user explicitly enables cellular.
- `waitsForConnectivity` should be true so a transfer waits for a path.
- Discretionary transfers are appropriate for home sync; they may wait for power and Wi-Fi.
- VPN and Tailscale addresses are not "local network" in Apple's sense. They still need ordinary network access, and they still follow the cellular policy the app sets.
- ATS applies. Home-server upload uses TLS 1.3. There is no HTTP fallback and no arbitrary-loads exception.
- The app does not request Photo Library access. Capture stays in the app container, so clips do not appear in Apple Photos. The same capture path is never written to a Google Photos collection.

## Recommended product shape

Build **Skycar as an iPhone dashcam that assumes CarPlay is someone else's app**.

Parked setup, every drive:

1. Seat the phone, plug USB-C, unlock.
2. Open Skycar and start the trip while still parked.
3. Leave Skycar on the phone. Use CarPlay for Maps, music, and calls.
4. On arrival, stop the trip on the phone after parking.

Optional helpers that stay inside the rules:

- Shortcuts automation: "When CarPlay connects, open Skycar." The driver still starts recording while parked. Opening the app is not the same as starting the camera from the background.
- Live Activity: recording state, elapsed time, queued size. Visible on the Lock Screen and CarPlay Dashboard.
- Dimmed recording screen with a large incident-lock control, usable only when parked or by a passenger.

Do not build a CarPlay dashcam UI, background video, or automatic camera start on cable insertion. Those conflict with the platform.

Android Auto is out of scope for this design. The repo is an iPhone + CarPlay product.
