# Home server

[`openapi.yaml`](openapi.yaml) is the ingest API. Behavior, storage layout, retention, and auth are in [`docs/home-server.md`](../docs/home-server.md). Transport security is in [`docs/security.md`](../docs/security.md).

The implementation is the `skycar` Python package in this directory. It speaks TLS 1.3 only, stores client-sealed objects, and keeps pairing codes on the local console.

```bash
python3 -m skycar init --dir local
python3 -m skycar --config local/config.toml pair-code
python3 -m skycar --config local/config.toml serve
PYTHONPATH=. python3 -m unittest tests.test_ingest
```

Copy [`config.example.toml`](config.example.toml) only as a template. Real listen addresses, certificates, keys, pairing codes, and cloud credentials stay in `server/local/` or the environment. That directory is gitignored.

Admin actions: `revoke`, `retention`, and `status`. Optional replication is `folder` or `s3`, configured locally. S3 keys are read from the environment names in the local config, never from this repository.

Driving analysis can watch this storage root after trips land. See [docs/analysis.md](../docs/analysis.md). The analysis config and keys stay in gitignored local files.
