"""Serve the joint dashboard: a static page, a Server-Sent Events stream, and
`POST /settings` to change teleop settings live.

The control loop calls `publish` every cycle; the stream sends the latest
snapshot to each browser at most every `STREAM_INTERVAL` seconds.
"""

import html
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from settings import LiveSettings

SCRIPT = Path(__file__).with_name("dashboard.js")
SHELL = (
    "<!doctype html><meta charset=utf-8><title>SO-100 follower</title>"
    '<body data-viewer="{viewer}"><script src=/dashboard.js></script>'
)
STREAM_INTERVAL = 0.05


class Dashboard:
    def __init__(
        self,
        port: int,
        settings: LiveSettings,
        viewer_url: str | None = None,
        host: str = "127.0.0.1",
    ) -> None:
        """`viewer_url` is the 3D view to embed, if any."""
        self.settings = settings
        self._shell = SHELL.format(viewer=html.escape(viewer_url or "")).encode()
        self._data = b""
        self._version = 0
        self._published = 0.0
        self._changed = threading.Condition()
        self.server = ThreadingHTTPServer((host, port), self._handler())
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://{host}:{self.server.server_port}/"

    def publish(self, snapshot: dict[str, Any]) -> None:
        now = time.perf_counter()
        if now - self._published < STREAM_INTERVAL:
            return
        self._published = now
        data = json.dumps(snapshot).encode()
        with self._changed:
            self._data, self._version = data, self._version + 1
            self._changed.notify_all()

    def _next(self, version: int) -> tuple[int, bytes | None]:
        """Wait up to a second for a snapshot newer than `version`."""
        with self._changed:
            self._changed.wait_for(lambda: self._version != version, timeout=1.0)
            if self._version == version:
                return version, None
            return self._version, self._data

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path == "/":
                    self._send(dashboard._shell, "text/html; charset=utf-8")
                elif self.path == "/dashboard.js":
                    self._send(SCRIPT.read_bytes(), "text/javascript; charset=utf-8")
                elif self.path == "/events":
                    self._stream()
                else:
                    self.send_error(404)

            def do_POST(self) -> None:
                if self.path != "/settings":
                    self.send_error(404)
                    return
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    changes = json.loads(self.rfile.read(length))
                    if not isinstance(changes, dict):
                        raise TypeError("expected a JSON object")
                    updated = dashboard.settings.update(changes)
                except (ValueError, TypeError) as error:  # ValueError includes bad JSON
                    body = json.dumps({"error": str(error)}).encode()
                    self._send(body, "application/json", 400)
                    return
                self._send(json.dumps(updated.to_dict()).encode(), "application/json")

            def _send(self, body: bytes, content_type: str, code: int = 200) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _stream(self) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                version = 0
                try:
                    while True:
                        version, data = dashboard._next(version)
                        # A comment line keeps idle connections open.
                        self.wfile.write(
                            b"data: " + data + b"\n\n" if data else b":\n\n"
                        )
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, format: str, *args: Any) -> None:
                pass  # keep the terminal for the control loop

        return Handler
