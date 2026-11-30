"""Serve the joint dashboard: a static page, the 3D view's files, a Server-Sent
Events stream, and JSON `POST` actions (`/settings`, `/control`) handled by the
supervisor.

`publish` is called with every snapshot; the stream sends the latest one to each
browser at most every `STREAM_INTERVAL` seconds, unless it's forced through.
"""

import json
import threading
import time
from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
SCRIPTS = {"/dashboard.js": HERE / "dashboard.js", "/viewer.js": HERE / "viewer.js"}
# The import map lets three.js's addons find it as "three".
SHELL = (
    b"<!doctype html><meta charset=utf-8><title>SO-100 follower</title>"
    b'<script type=importmap>{"imports": {"three": "/three/three.module.js"}}</script>'
    b"<body><script type=module src=/dashboard.js></script>"
)
TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json",
    ".stl": "model/stl",
}
# Takes the posted JSON object and returns the reply, or raises ValueError/TypeError.
Action = Callable[[dict[str, Any]], dict[str, Any]]
STREAM_INTERVAL = 0.05


class Dashboard:
    def __init__(
        self,
        port: int,
        actions: Mapping[str, Action],
        host: str = "127.0.0.1",
        files: Mapping[str, Path] | None = None,
    ) -> None:
        """`actions` maps a POST path to its handler, `files` a GET path to a
        file that doesn't change while it runs (the 3D view's)."""
        self.actions = actions
        self.files = files or {}
        self._data = b""
        self._version = 0
        self._published = 0.0
        self._changed = threading.Condition()
        self.server = ThreadingHTTPServer((host, port), self._handler())
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://{host}:{self.server.server_port}/"

    def publish(self, snapshot: dict[str, Any], force: bool = False) -> None:
        """`force` skips the rate limit, for changes that mustn't be dropped."""
        now = time.perf_counter()
        if not force and now - self._published < STREAM_INTERVAL:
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
                    self._send(SHELL, "text/html; charset=utf-8")
                elif self.path in SCRIPTS:
                    self._send(SCRIPTS[self.path].read_bytes(), TYPES[".js"])
                elif self.path == "/events":
                    self._stream()
                elif path := dashboard.files.get(self.path):
                    self._send(path.read_bytes(), TYPES[path.suffix], cache=True)
                else:
                    self.send_error(404)

            def do_POST(self) -> None:
                action = dashboard.actions.get(self.path)
                if action is None:
                    self.send_error(404)
                    return
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    request = json.loads(self.rfile.read(length))
                    if not isinstance(request, dict):
                        raise TypeError("expected a JSON object")
                    reply = action(request)
                except (ValueError, TypeError) as error:  # ValueError includes bad JSON
                    body = json.dumps({"error": str(error)}).encode()
                    self._send(body, "application/json", 400)
                    return
                self._send(json.dumps(reply).encode(), "application/json")

            def _send(
                self,
                body: bytes,
                content_type: str,
                code: int = 200,
                cache: bool = False,
            ) -> None:
                self.send_response(code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header(
                    "Cache-Control", "max-age=3600" if cache else "no-store"
                )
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
