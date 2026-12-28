# Skycar

Personal dashcam and trip tracker. The phone docks in the car, records the road while CarPlay handles navigation, and uploads sealed footage and tracks to a home server, a cloud destination, or both when a trusted path is available.

![Skycar dash dock from the windshield side, holding a bare iPhone 16e with the camera corner open and a USB-C cable](hardware/mount.png)

![Placement guide of the same dock on a 2022 Corolla sedan dash, left of the center screen, with the phone screen facing the driver](hardware/corolla-mount.png)

The second picture is a placement guide for a stock 2022 Corolla sedan. The phone screen faces the driver and the rear camera faces the windshield. The dock stays on the dash, left of the center screen. The picture is not a measured install. Details are in [2022 Corolla fit](docs/corolla-fit.md).

This repository is public. It holds the product design, the iOS app, the home ingest server, printable dock files, the ingest API contract, and a local driving-analysis suite. Secrets, keys, tokens, credentials, and real server addresses do not belong here.

## Design

- [System architecture](docs/architecture.md) — phone, dock, CarPlay, capture, tracks, upload, and offline behavior
- [iOS and CarPlay constraints](docs/ios-constraints.md) — what a third-party app can do, and the recommended product shape
- [Security model](docs/security.md) — TLS, device auth, encryption, replay protection, private-path upload
- [Storage and deletion](docs/storage.md) — home and cloud destinations, credentials, delete after confirm, no Photos library
- [App screens and flows](docs/app.md)
- [Data model](docs/data-model.md) — trips, clips, events, tracks, destinations, receipts
- [Home server](docs/home-server.md) — ingest, storage, retention, auth, resume, integrity
- [Hardware](docs/hardware.md) — phone class, retention, cable routing, heat, print guidance
- [2022 Corolla fit](docs/corolla-fit.md) — dash placement guide for the stock 2022 sedan
- [Dock assembly](docs/assembly.md)
- [Driving analysis](docs/analysis.md) — trips, events, and review on the owner's machine
- [Analysis API](docs/analysis-api.md) — stored and returned analysis fields, commands, and local review endpoints
- [Analysis web app](docs/analysis-web.md) — Next.js review UI for analysis output, private on the home server and ready for a later Vercel host
- [Sealed object format](docs/sealed-format.md)

## iOS app

Open [`ios/Skycar.xcodeproj`](ios/Skycar.xcodeproj) on a Mac and run it on a physical iPhone. Signing and install steps are in [`ios/README.md`](ios/README.md). Skycar records while it is in the foreground. CarPlay stays the car UI. Clips and tracks stay in app-private storage. The app does not request Photo Library access and does not save to Apple Photos or Google Photos. Linux checks for the iOS tree are `cd ios/tests && python3 -m unittest test_ios_app test_pipeline_layout`. Those checks are not a phone test.

Destination policy is home only, cloud only, or home and cloud. A local clip is deleted only after every required destination returns a matching receipt. See [`ios/README.md`](ios/README.md).

## Home server

```bash
cd server
python3 -m skycar init --dir local
python3 -m skycar --config local/config.toml pair-code
python3 -m skycar --config local/config.toml serve
```

`init` writes the TLS identity, storage key, and config under `server/local/`, which is gitignored. The default listen address is `127.0.0.1`. Set a private LAN or overlay address only in that local config. TLS 1.3 is required. Health sends no credentials and no footage.

Run the ingest tests with `cd server && PYTHONPATH=. python3 -m unittest tests.test_ingest`.

## Print the dock

Default phone class is a bare iPhone 16e. The iPhone 18 Pro dock is an option in [`hardware/options/iphone-18-pro/`](hardware/options/iphone-18-pro/), with its own CAD and print files. Adapt the variables in the OpenSCAD file for another phone.

```bash
openscad -D 'part="gauge"'   -o gauge.stl   hardware/openscad/skycar_mount.scad
openscad -D 'part="cradle"'  -o cradle.stl  hardware/openscad/skycar_mount.scad
openscad -D 'part="latch"'   -o latch.stl   hardware/openscad/skycar_mount.scad
openscad -D 'part="latches"' -o latches.stl hardware/openscad/skycar_mount.scad
openscad -D 'part="arm"'     -o arm.stl     hardware/openscad/skycar_mount.scad
openscad -D 'part="base"'    -o base.stl    hardware/openscad/skycar_mount.scad
```

Prebuilt meshes are in [`hardware/stl/`](hardware/stl/). Print the gauge first. The two-latch plate is [`hardware/stl/skycar-latches.stl`](hardware/stl/skycar-latches.stl).

## Analyze a trip

Analysis runs locally on decrypted trip data. It does not upload footage.

```bash
python3 -m pip install -r analysis/requirements.txt
PYTHONPATH=analysis python3 -m skycar_analysis fixture /tmp/skycar-fixture
PYTHONPATH=analysis python3 -m skycar_analysis analyze /tmp/skycar-fixture -o /tmp/skycar-analysis
```

Open `/tmp/skycar-analysis/index.html` to review the result. Details are in [docs/analysis.md](docs/analysis.md).

On the home server, after trips start landing in private storage:

```bash
PYTHONPATH=analysis python3 -m skycar_analysis home init --dir analysis/local
PYTHONPATH=analysis python3 -m skycar_analysis home start --config analysis/local/config.toml
```

`analysis/local/` is gitignored. Put the archive key there. The watcher serves the review on localhost only.

The Next.js review UI is in [`web/`](web/). Point `SKYCAR_ANALYSIS_DIR` at the analysis output folder. Keep that app on a private path. Details are in [docs/analysis-web.md](docs/analysis-web.md).

## Home server contract

[`server/openapi.yaml`](server/openapi.yaml)

Do not commit tokens, pairing codes, certificates, keys, cloud credentials, or a real server address.
