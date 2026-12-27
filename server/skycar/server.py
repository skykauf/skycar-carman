from __future__ import annotations

import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .config import Config
from .core import Ingest


class SkycarHTTPServer(ThreadingHTTPServer):
    def __init__(self, cfg: Config, ingest: Ingest):
        super().__init__((cfg.listen_host, cfg.listen_port), Handler)
        self.cfg = cfg
        self.ingest = ingest
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_3
        ctx.maximum_version = ssl.TLSVersion.TLSv1_3
        ctx.load_cert_chain(str(cfg.tls_cert), str(cfg.tls_key))
        self.socket = ctx.wrap_socket(self.socket, server_side=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: SkycarHTTPServer

    def log_message(self, fmt: str, *args) -> None:
        # Avoid logging tokens, pairing codes, or bodies.
        sys_stderr = __import__("sys").stderr
        sys_stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_HEAD(self) -> None:
        self._dispatch("HEAD")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PUT(self) -> None:
        self._dispatch("PUT")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        headers = {k.lower(): v for k, v in self.headers.items()}
        ingest = self.server.ingest

        if path == "/v1/health" and method == "GET":
            return self._json(200, {"ok": True})
        if path == "/v1/pair" and method == "POST":
            status, payload = ingest.pair(_json_body(body))
            return self._json(status, payload)
        if path == "/v1/session" and method == "POST":
            status, payload = ingest.session(_json_body(body))
            return self._json(status, payload)

        device_id, err = ingest.authenticate(method, path, headers, body)
        if err:
            return self._json(err[0], err[1])

        parts = [p for p in path.split("/") if p]
        try:
            if parts == ["v1", "trips"] and method == "GET":
                status, payload = ingest.list_trips(device_id)
                return self._json(status, payload)
            if len(parts) == 3 and parts[:2] == ["v1", "trips"] and method == "PUT":
                status, payload = ingest.upsert_trip(device_id, parts[2], _json_body(body))
                return self._json(status, payload)
            if len(parts) == 3 and parts[:2] == ["v1", "trips"] and method == "GET":
                status, payload = ingest.trip_detail(device_id, parts[2])
                return self._json(status, payload)
            if len(parts) == 4 and parts[:2] == ["v1", "trips"] and parts[3] == "manifest" and method == "PUT":
                status, payload = ingest.put_manifest(device_id, parts[2], _json_body(body))
                return self._json(status, payload)
            if len(parts) == 4 and parts[:2] == ["v1", "trips"] and parts[3] == "events" and method == "PUT":
                status, payload = ingest.put_events(device_id, parts[2], _json_body(body))
                return self._json(status, payload)
            if parts == ["v1", "uploads"] and method == "POST":
                status, payload = ingest.begin_upload(device_id, _json_body(body))
                return self._json(status, payload)
            if len(parts) == 3 and parts[:2] == ["v1", "uploads"] and method == "HEAD":
                status, payload, extra = ingest.upload_offset(device_id, parts[2])
                return self._json(status, payload, extra, head=True)
            if len(parts) == 3 and parts[:2] == ["v1", "uploads"] and method == "PATCH":
                offset = int(headers.get("upload-offset") or -1)
                status, payload, extra = ingest.append_upload(device_id, parts[2], offset, body)
                return self._json(status, payload, extra)
            if len(parts) == 4 and parts[:2] == ["v1", "uploads"] and parts[3] == "complete" and method == "POST":
                status, payload = ingest.complete_upload(device_id, parts[2])
                return self._json(status, payload)
            if len(parts) == 3 and parts[:2] == ["v1", "objects"] and method in {"GET", "HEAD"}:
                status, payload, extra = ingest.fetch_object(device_id, parts[2])
                if status == 200 and isinstance(payload, (bytes, bytearray)):
                    return self._bytes(status, bytes(payload), extra, head=(method == "HEAD"))
                return self._json(status, payload if isinstance(payload, dict) else {"error": "server_error"})
        except Exception:
            return self._json(500, {"error": "server_error"})
        return self._json(404, {"error": "not_found"})

    def _json(self, status: int, payload: dict, extra: dict | None = None, head: bool = False) -> None:
        data = b"" if head or status == 204 else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        if not head and status != 204:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(0 if head else len(data)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not head and data:
            self.wfile.write(data)

    def _bytes(self, status: int, payload: bytes, extra: dict | None = None, head: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if not head:
            self.wfile.write(payload)


def serve(cfg: Config) -> None:
    ingest = Ingest(cfg)
    httpd = SkycarHTTPServer(cfg, ingest)

    def retention_loop() -> None:
        while True:
            try:
                ingest.apply_retention()
            except Exception:
                pass
            threading.Event().wait(3600)

    threading.Thread(target=retention_loop, daemon=True).start()
    print(f"Skycar ingest listening on https://{cfg.listen_host}:{cfg.listen_port}", flush=True)
    httpd.serve_forever()


def _json_body(body: bytes):
    if not body:
        return {}
    return json.loads(body.decode("utf-8"))
