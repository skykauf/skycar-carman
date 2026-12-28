# Analysis web app

The analysis web app is a Next.js review UI for the JSON and thumbnails written by the driving-analysis suite. It runs on the owner's machine or home server. The same app is set up so a later Vercel deployment can read a private analysis API instead of a local folder.

It does not decrypt footage, and it does not write results to Apple Photos or Google Photos. The output it reads contains coordinates, event times, and frame thumbnails. Keep the app on a private path. Do not publish the review port, and do not turn on Tailscale Funnel for it.

Related reading: [analysis.md](analysis.md), [analysis-api.md](analysis-api.md), [home-server.md](home-server.md), [security.md](security.md).

## What it shows

- Trip list with start, destination, distance, duration, max speed, and event count
- One page per event with its time, speed, location, closest sampled frame, and position on the track
- One trip page with metrics, a local track and speed sketch, events, model labels, warnings, and sampled frames

The track sketch is drawn from the analysis samples. The app does not call a map service. A location links to Apple Maps, and following that link sends that one coordinate to Apple. Addresses come from the offline map, not a web service.

The start and destination are the first and last GPS fixes of the trip.

## Data sources

The app reads analysis output in one of two ways. Set only one source.

| Variable | Meaning |
| --- | --- |
| `SKYCAR_ANALYSIS_DIR` | Local analysis output folder. Use this on the home server or a development machine. The folder is the one that contains `index.json` and `trips/`. |
| `SKYCAR_ANALYSIS_API_URL` | Base URL of another copy of this app, or of a private analysis API that speaks the same routes. A future Vercel deployment uses this. |
| `SKYCAR_ANALYSIS_API_TOKEN` | Optional bearer token sent to that remote API. Keep the token out of git. |

If neither source is set, the trip list explains that analysis data is not configured.

The filesystem source reads:

```
index.json
trips/{trip_id}/summary.json
trips/{trip_id}/metrics.json
trips/{trip_id}/events.json
trips/{trip_id}/samples.json
trips/{trip_id}/thumbs/{clip_id}-{n}.png
```

Trip ids and thumbnail names must be UUIDs. Other paths are rejected.

## Addresses and place names

Locations show as street addresses from the [offline map](analysis.md#offline-map). The owner can also name a spot. Set `SKYCAR_PLACES_FILE` on the machine that reads the analysis folder to a private JSON file:

```json
[
  { "name": "Home", "lat": 0.0, "lon": 0.0, "radius_m": 150 }
]
```

A trip end within `radius_m` meters takes the nearest matching name. `radius_m` defaults to 150. The file is read on each request, so an edit needs no restart. Keep it in a gitignored folder such as `analysis/local/`.

## Local run

Analyze a trip first, then start the app against that output folder:

```bash
PYTHONPATH=analysis python3 -m skycar_analysis fixture /tmp/skycar-fixture
PYTHONPATH=analysis python3 -m skycar_analysis analyze /tmp/skycar-fixture -o /tmp/skycar-analysis

cd web
npm install
SKYCAR_ANALYSIS_DIR=/tmp/skycar-analysis npm run dev
```

Open `http://127.0.0.1:3000`. The fixture coordinates are fictional.

## Home server

Build on the machine that will serve the app. Bind the process to localhost. Reach it from another device on the tailnet, not from the public internet.

```bash
cd web
npm install
npm run build
cp -r public .next/standalone/
cp -r .next/static .next/standalone/.next/
SKYCAR_ANALYSIS_DIR=/path/to/analysis/out HOSTNAME=127.0.0.1 PORT=8780 node .next/standalone/server.js
```

`/path/to/analysis/out` is the private analysis output directory on that machine. Do not commit that path if it names a real home folder.

A placeholder systemd unit is [`web/skycar-analysis-web.service.example`](../web/skycar-analysis-web.service.example). Copy it on the server and edit the paths there.

To open the localhost app from another tailnet device, publish it with Tailscale Serve on a tailnet-only port. Do not use Funnel.

```bash
tailscale serve --bg --https=8780 http://127.0.0.1:8780
```

The review URL is then the machine's tailnet HTTPS name on that port. The real name stays off this repository.

The Python review server from `skycar_analysis serve` can stay on localhost. This web app is a separate private view of the same output folder.

## Later Vercel deployment

The app is a standard Next.js project in `web/`. Point the Vercel project root at `web/`. Do not upload analysis output, thumbnails, keys, or a real home address with the deployment.

A Vercel copy cannot read the home analysis folder. Set:

```bash
SKYCAR_ANALYSIS_API_URL=https://private-analysis.example
SKYCAR_ANALYSIS_API_TOKEN=...
```

The remote base must expose:

| Method | Path | Response |
| --- | --- | --- |
| GET | `/api/health` | `{ "ok": true, "source": "filesystem" }` |
| GET | `/api/index` | `index.json` |
| GET | `/api/trips/{trip_id}` | `{ summary, metrics, events, samples }` |
| GET | `/api/trips/{trip_id}/thumbs/{clip_id}-{n}.png` | PNG thumbnail |

The home app already serves those routes from the local analysis folder. A future public host still needs its own access control. Trip tracks and thumbnails are private even after the UI moves to Vercel. Keep the home analysis API on a private path, and do not put the archive key or storage key in the web app.

## Privacy

The pages show where a trip went and what the camera saw. Bind the server to localhost. Publish it only on a private overlay. Do not commit `.env` files, analysis output, or footage.
