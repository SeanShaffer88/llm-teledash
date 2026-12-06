"""HTTP server exposing the telemetry dashboard and a JSON metrics API."""
from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .collector import MetricsStore

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
}


class TelemetryServer:
    def __init__(self, store: MetricsStore, host: str = "127.0.0.1", port: int = 8080):
        self.store = store
        handler = self._make_handler()
        self.httpd = ThreadingHTTPServer((host, port), handler)

    @property
    def address(self) -> str:
        host, port = self.httpd.server_address[:2]
        return f"{host}:{port}"

    def _make_handler(self):
        store = self.store

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send_json(self, obj, status: int = 200):
                body = json.dumps(obj).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _send_file(self, rel: str):
                full = os.path.normpath(os.path.join(STATIC_DIR, rel))
                if not full.startswith(STATIC_DIR + os.sep) or not os.path.isfile(full):
                    self.send_error(404)
                    return
                ext = os.path.splitext(full)[1].lower()
                with open(full, "rb") as fh:
                    data = fh.read()
                self.send_response(200)
                self.send_header("Content-Type", CONTENT_TYPES.get(ext, "application/octet-stream"))
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if parsed.path == "/api/metrics":
                    window = float(query.get("window", ["60"])[0])
                    self._send_json(
                        {
                            "generated_at": time.time(),
                            "window_seconds": window,
                            "endpoints": store.all_summaries(window),
                        }
                    )
                elif parsed.path == "/api/series":
                    name = query.get("name", [""])[0]
                    window = float(query.get("window", ["300"])[0])
                    if name not in store.endpoints():
                        self._send_json({"error": "unknown endpoint"}, status=404)
                    else:
                        self._send_json({"endpoint": name, "points": store.series(name, window)})
                elif parsed.path in ("/", "/index.html"):
                    self._send_file("index.html")
                else:
                    self._send_file(parsed.path.lstrip("/"))

        return Handler

    def serve_forever(self):
        self.httpd.serve_forever()

    def start_background(self):
        import threading

        thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        thread.start()
        return thread

    def shutdown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
