# Skycar

Personal dashcam and trip tracker. The phone docks in the car, records the road while CarPlay handles navigation, and uploads sealed footage and tracks to a home server, a cloud destination, or both when a trusted path is available.

This repository is public. It holds the product design, printable dock files, the ingest API contract, and a local driving-analysis suite. The iOS app is not implemented yet. Secrets, keys, tokens, credentials, and real server addresses do not belong here.

## Design

- [System architecture](docs/architecture.md) — phone, dock, CarPlay, capture, tracks, upload, and offline behavior
- [iOS and CarPlay constraints](docs/ios-constraints.md) — what a third-party app can do, and the recommended product shape
- [Security model](docs/security.md) — TLS, device auth, encryption, replay protection, private-path upload
- [Storage and deletion](docs/storage.md) — home and cloud destinations, credentials, delete after confirm, no Photos library
- [App screens and flows](docs/app.md)
- [Data model](docs/data-model.md) — trips, clips, events, tracks, destinations, receipts
- [Home server](docs/home-server.md) — ingest, storage, retention, auth, resume, integrity
- [Hardware](docs/hardware.md) — phone class, retention, cable routing, heat, print guidance
- [Dock assembly](docs/assembly.md)
- [Driving analysis](docs/analysis.md) — trips, events, and review on the owner's machine
- [Sealed object format](docs/sealed-format.md)

## Print the dock

Default phone class is a bare iPhone 18 Pro. Adapt the variables in the OpenSCAD file for another phone.

```bash
openscad -D 'part="gauge"'  -o gauge.stl  hardware/openscad/skycar_mount.scad
openscad -D 'part="cradle"' -o cradle.stl hardware/openscad/skycar_mount.scad
openscad -D 'part="latch"'  -o latch.stl  hardware/openscad/skycar_mount.scad
openscad -D 'part="arm"'    -o arm.stl    hardware/openscad/skycar_mount.scad
openscad -D 'part="base"'   -o base.stl   hardware/openscad/skycar_mount.scad
```

Prebuilt meshes are in [`hardware/stl/`](hardware/stl/). Print the gauge first.

## Analyze a trip

Analysis runs locally on decrypted trip data. It does not upload footage.

```bash
python3 -m pip install -r analysis/requirements.txt
PYTHONPATH=analysis python3 -m skycar_analysis fixture /tmp/skycar-fixture
PYTHONPATH=analysis python3 -m skycar_analysis analyze /tmp/skycar-fixture -o /tmp/skycar-analysis
```

Open `/tmp/skycar-analysis/index.html` to review the result. Details are in [docs/analysis.md](docs/analysis.md).

## Home server contract

[`server/openapi.yaml`](server/openapi.yaml)

Do not commit tokens, pairing codes, certificates, keys, cloud credentials, or a real server address.
