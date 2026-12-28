# Driving analysis

The analysis suite reads a Skycar trip after the owner decrypts it, or decrypts sealed objects locally with the archive key. It runs on the owner's machine or home server. It does not upload footage, and it does not write results to Apple Photos or Google Photos.

The suite consumes the phone layout and the home-server layout the ingest server writes. Field types, units, nullability, commands, and the local review endpoints are in [analysis-api.md](analysis-api.md). See also [data-model.md](data-model.md), [storage.md](storage.md), [security.md](security.md), and [home-server.md](home-server.md).

## What it reads

Phone layout, under the app container:

```
trips/{trip_id}/
  trip.json
  events.jsonl
  tracks/{chunk_id}.sealed
  clips/{clip_id}.sealed
  clips/{clip_id}.json
```

Home-server layout, under the storage root:

```
devices/{device_id}/trips/{trip_id}/
  trip.json
  events.jsonl
  tracks/{chunk_id}.json
  tracks/trip.gpx
  clips/{clip_id}.sealed
  clips/{clip_id}.json
```

Plain JSON tracks, GPX, and decrypted `.mp4` or `.mov` clips are accepted so a trip can be reviewed after the owner opens the archive. A `.capture` file is treated as unfinished recorder output.

The phone writes trip and event JSON with its own field names (`tripId`, `speedMps`, and the rest). The home upload sends the snake_case trip, clip, and event fields the analysis suite uses, including clip duration, lock, and event `clip_id`. The suite reads both the phone camelCase layout and the server snake_case layout.

Sealed files use the envelope in [sealed-format.md](sealed-format.md). The archive key comes from `--archive-key` or `SKYCAR_ARCHIVE_KEY`. A home-server archive also needs `--storage-key` or `SKYCAR_STORAGE_KEY`, because the server wraps each client object again before writing disk. Keys are not written into the results. Temporary plaintext exists only in a private scratch directory for the length of the run.

If `motion.jsonl` is present, the suite reads it. The app watches the accelerometer only to lock a clip when the magnitude passes about 2.6 g. It does not store that stream. Incident lock records that a tap or a spike happened.

## Run it

```bash
python3 -m pip install -r analysis/requirements.txt
export PYTHONPATH=analysis

# Synthetic trip, for a local trial. Coordinates are fictional.
python3 -m skycar_analysis fixture /tmp/skycar-fixture
python3 -m skycar_analysis analyze /tmp/skycar-fixture -o /tmp/skycar-analysis
python3 -m skycar_analysis show /tmp/skycar-analysis
python3 -m skycar_analysis serve /tmp/skycar-analysis
```

`serve` listens on `127.0.0.1` only. Open `index.html` in the output folder, or the local review URL the command prints.

For a sealed archive:

```bash
python3 -m skycar_analysis analyze /var/lib/skycar -o /var/lib/skycar-analysis --archive-key /path/to/local/archive-key --storage-key /path/to/local/storage-key
```

`/var/lib/skycar` is the placeholder storage root from the home-server doc. Use the owner's real root on that machine. Do not put the key, the root's real address, or the analysis output in this repository.

`python3 -m skycar_analysis device` reports whether this process can see a GPU.

## Signals

| Signal | Source | Meaning |
| --- | --- | --- |
| Duration, distance | Trip times and the track | How long the trip lasted and how far the fixes moved. Jumps from a bad fix are dropped. |
| Speed | `speed_mps`, or distance over time if speed is missing | Phone GPS speed. It is not wheel speed. |
| Heading | `course_deg`, or the bearing between fixes | Direction of travel. |
| Longitudinal acceleration | Change in speed | Braking and pull-away estimated from GPS. |
| Lateral acceleration | Speed times heading change | Cornering estimate. A noisy heading inflates it. |
| Altitude gain and loss | `altitude_m` | Climb and descent when the phone recorded altitude. GPS altitude is coarse. |
| Horizontal accuracy | `h_accuracy_m` | How much to trust a fix. Points worse than 40 m are counted. |
| Stops | Speed near zero for at least 8 seconds | A pause. A light, traffic, and a park look the same. |
| Hard brake, hard accel, hard corner | Thresholds on the derived trace | Review flags: about 3.0 m/s² braking, 2.5 m/s² acceleration, 3.5 m/s² lateral. |
| High speed | Speed at or above 31.3 m/s | A review flag near 70 mph. The posted limit is unknown. |
| GPS gap | More than 5 seconds between fixes | A hole in the track. |
| Video coverage | Clip durations against trip duration | How much of the trip has video. |
| Camera gap, thermal, storage, lock | `events.jsonl` and clip lock fields | Markers the phone already wrote. |
| Day or night | Sun elevation from latitude, longitude, and UTC time | Coarse light condition. Weather and tunnels are not known. |
| Frame labels | Sampled dashcam frames | `road`, `low_light`, `obstructed`, or `glare`, plus brightness, contrast, and sharpness. |
| Track-window labels | Short windows of speed, acceleration, and heading | `cruise`, `accel`, `brake`, `turn`, or `stop`. |

Each event in the review page includes a short meaning. Threshold events are flags for a person to check against the clip.

## Models and the GPU

Two small models ship with the package. Both were fit on synthetic examples so a review can run without downloading weights and without sending frames anywhere.

- The track model classifies short windows of the GPS trace.
- The frame model classifies sampled dashcam frames.

If `torch` is installed and it can see CUDA or Apple MPS, both models run on that device. If torch is absent, or no GPU is visible, the same weights run in numpy on the CPU. Set `SKYCAR_DEVICE=cpu` to force the CPU. This repository does not name a GPU host.

A GPU helps when a trip has many clips and the owner raises `--frames`. The metrics and the threshold events do not need a GPU.

## Offline map

A local copy of OpenStreetMap supplies street addresses, road names, posted speed limits, stop signs, and traffic signals. No coordinate leaves the machine. Download a regional extract, then build the lookup once:

```bash
python3 -m pip install osmium
curl -LO https://download.geofabrik.de/north-america/us/massachusetts-latest.osm.pbf
PYTHONPATH=analysis python3 -m skycar_analysis.offmap massachusetts-latest.osm.pbf analysis/local/offmap.sqlite
```

The home config reads `offline_map`, default `analysis/local/offmap.sqlite`. A one-shot run takes `--map`. Without the file, addresses and limits are left out. Analyze trips again after adding or refreshing it. Map data is (c) OpenStreetMap contributors, under the ODbL.

With a map, a stop near a sign or signal says so, and an `over_limit` event marks at least 5 seconds at 10 mph or more above the mapped limit. Many roads have no mapped limit. Rolling stops are not flagged, because the map does not say reliably which approach a sign faces.

The phone also records the largest user acceleration (gravity removed) and rotation rate beside each GPS fix. A peak of 0.6 g or more is a `jolt` event.

## What the setup cannot know

- The posted speed limit, a stop sign, or a signal where the offline map lacks it or there is no map. This suite does not call a map service.
- Who was driving, whether a seatbelt was used, or whether a phone was handled. The camera faces the road.
- Cabin conversation. The microphone stays off while CarPlay is connected.
- What happened on the road while video was stopped. The track can continue; the picture cannot.
- A continuous bump and vibration waveform. Only one peak per GPS fix is kept.
- Road name, lane, or traffic around the car.
- Whether a hard brake was required. The flag only says speed fell quickly.

## Output

```
index.json
index.html
trips/{trip_id}/
  summary.json
  metrics.json
  events.json
  samples.json
  track.geojson
  report.html
  thumbs/
```

The output folder contains decrypted facts about where the owner drove, and thumbnails from the clips. Keep it off the public repository, off Apple Photos, and off Google Photos.

## Home server

Analysis is a local read of the archive. It does not add a public ingest port, and it does not relax TLS, device authentication, or client sealing. The home server can keep storing ciphertext. Decryption for review happens only where the owner supplies the archive key.

### Start and manage

```bash
python3 -m pip install -r analysis/requirements.txt
PYTHONPATH=analysis python3 -m skycar_analysis home init --dir analysis/local
```

`init` writes `analysis/local/config.toml`. That directory is gitignored. Put the archive key in the file named by `archive_key`. Point `storage_key` at the ingest server's local storage key. Point `storage_root` at the ingest storage root. Do not commit those files.

Start the watcher:

```bash
PYTHONPATH=analysis python3 -m skycar_analysis home start --config analysis/local/config.toml
```

The watcher checks the storage root, waits until a trip's manifest objects are on disk, analyzes the trip, and serves the review pages on `127.0.0.1` only. A GPU is used when this process can see one. Otherwise it uses the CPU.

The Next.js app in [`web/`](../web/) can read the same output folder. Keep that review on a private path. See [analysis-web.md](analysis-web.md).

```bash
PYTHONPATH=analysis python3 -m skycar_analysis home status --config analysis/local/config.toml
PYTHONPATH=analysis python3 -m skycar_analysis home rerun TRIP_ID --config analysis/local/config.toml
PYTHONPATH=analysis python3 -m skycar_analysis home open --config analysis/local/config.toml
```

`status` shows whether the watcher is running, which device it will use, and each trip's state. `rerun` analyzes one trip again. `open` prints the private `index.html` path.

An example systemd unit is [`analysis/skycar-analysis.service.example`](../analysis/skycar-analysis.service.example). Copy it on the server and edit the paths there. The committed example uses `/opt/skycar`, which is a placeholder.
