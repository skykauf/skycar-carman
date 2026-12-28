# Skycar iOS app

Open `Skycar.xcodeproj` in Xcode on a Mac and run it on a physical iPhone. This Linux tree cannot compile or install the iOS target. The checks in `ios/tests` cover project layout, Photos isolation, recovery-phrase flow, TLS pin hashing, and the trip rules. They are not a device test.

The app records dashcam video and GPS tracks into Application Support only. It does not include Photo Library usage strings and does not save to Apple Photos or Google Photos. CarPlay is left to Maps and audio apps. Skycar records while it is the foreground app.

Pairing, the home server URL, and cloud credentials are entered on the phone. The placeholder URL is `https://skycar.home.arpa`. Do not commit a real address, token, or recovery phrase.

The app is not locked to one iPhone model. It uses the rear wide camera on any iPhone that runs iOS 17 or later. The default printed dock is sized for a bare iPhone 16e. If the phone is a different model, the dock may not fit. The app still runs.

## Open, sign, and install on a Mac

Use a physical phone. The Simulator cannot prove the rear camera.

1. On the Mac, install a current Xcode from the Mac App Store. The Xcode version must support the iOS version on the phone. If Xcode says the phone’s iOS is too new, update Xcode or the phone’s device support.
2. Clone `https://github.com/skykauf/skycar-carman` and check out `main`.
3. Open `ios/Skycar.xcodeproj` in Xcode. A shared Skycar scheme is included.
4. Select the Skycar target, open Signing & Capabilities, and choose your Apple ID team. To keep the team out of git, do not pick it there. Put `DEVELOPMENT_TEAM = YOURTEAMID` in `ios/Local.xcconfig`, which is gitignored and read through `ios/Signing.xcconfig`. A free personal team is enough for a development install. Leave signing automatic. If `app.skycar.Skycar` is already taken on that team, change the bundle id.
5. Connect the iPhone with USB-C, unlock it, and tap Trust.
6. On the phone, turn on Developer Mode in Settings, Privacy & Security, then restart when asked.
7. In Xcode, pick that iPhone as the run destination and press Run.
8. If the phone refuses to launch the app, open Settings, General, VPN & Device Management, and trust the developer certificate.
9. On first launch, write down the 24-word recovery phrase before Finish setup. Allow Camera, Location, and Local Network when asked. Pair with the home server if it is running, and compare the TLS pin on the phone with the SPKI pin printed by `python3 -m skycar init`. Confirm the parked test clip does not appear in Photos.

Recording does not need the home server. Upload stays queued while the server URL is still the placeholder `https://skycar.home.arpa`.

## Linux checks

```bash
cd ios/tests
python3 -m unittest test_ios_app test_pipeline_layout
```

`test_pipeline_layout` writes a phone trip folder, loads it with the analysis suite, stores the same objects through home ingest, and confirms the analysis watcher can read the landed trip. These checks run on Linux. They are not an Xcode or device test.
