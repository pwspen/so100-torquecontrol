"""Run the control loop as a child process the dashboard can start, stop and restart.

`Supervisor` lives in the `uv run main.py` process: it serves the dashboard and
spawns `main.py <command> --supervised`, so every start loads the newest code.
`Link` is the child's end. The child sends snapshots as JSON lines on its stdout,
gets its starting settings in `SETTINGS_ENV` and changes as JSON lines on its
stdin, and prints to stderr. The supervisor echoes that, and any stdout line
that isn't a snapshot, to the terminal and keeps the end of it for the
dashboard. See supervisor.md.
"""

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import IO, Any

from control.settings import LiveSettings
from control.telemetry import status_line
from dashboard.dashboard import STREAM_INTERVAL, Dashboard

STOP_TIMEOUT = 5.0  # s a child gets to stop cleanly before it's killed
SETTINGS_ENV = "ROBOT_SETTINGS"  # the child's starting settings, as JSON
LOG_LINES = 40  # lines of child output the dashboard shows
PRINT_INTERVAL = 0.5  # s between terminal status lines


def stop_signal() -> threading.Event:
    """An event set on the first Ctrl+C or SIGTERM, so the loop can finish its
    cycle and clean up. A second one ends the process at once."""
    stop = threading.Event()

    def handle(signum: int, _frame: object) -> None:
        stop.set()
        signal.signal(signum, signal.SIG_DFL)

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, handle)
    return stop


class Link:
    """The child's end of the pipes to the supervisor."""

    def __init__(self, settings: LiveSettings, stop: threading.Event) -> None:
        """Applies the starting settings, then listens for changes in the
        background, so nothing here can block the loop. Sets `stop` when the
        supervisor goes away."""
        self._out = os.fdopen(os.dup(1), "w")
        os.dup2(2, 1)  # print() goes to stderr, keeping stdout for snapshots
        self._settings = settings
        self._stop = stop
        self._sent = 0.0
        self._apply(os.environ.get(SETTINGS_ENV, "{}"))
        threading.Thread(target=self._listen, daemon=True).start()

    def send(self, snapshot: dict[str, Any]) -> None:
        now = time.perf_counter()
        if now - self._sent < STREAM_INTERVAL:
            return
        self._sent = now
        try:
            self._out.write(json.dumps(snapshot) + "\n")
            self._out.flush()
        except OSError:  # the supervisor is gone
            self._stop.set()

    def _apply(self, line: str) -> None:
        try:
            self._settings.update(json.loads(line))
        except (ValueError, TypeError) as error:
            print(f"Ignoring settings from the supervisor: {error}")

    def _listen(self) -> None:
        for line in sys.stdin:
            self._apply(line)
        self._stop.set()


class Supervisor:
    def __init__(
        self,
        command: list[str],
        settings: LiveSettings,
        port: int,
        files: Mapping[str, Path] | None = None,
    ) -> None:
        """`command` starts the child. `settings` outlive it: a restarted child
        gets the dashboard's latest values. `files` are the 3D view's, served
        by the dashboard."""
        self.command = command
        self.settings = settings
        self._lock = threading.RLock()  # one start/stop at a time
        self._process: subprocess.Popen[str] | None = None
        self._state = "stopped"
        self._exit_code: int | None = None
        self._stopping = False
        self._log: deque[str] = deque(maxlen=LOG_LINES)
        self._printed = 0.0
        self.dashboard = Dashboard(
            port,
            {"/settings": self._change_settings, "/control": self._control},
            files=files,
        )
        self.url = self.dashboard.url

    def state(self) -> dict[str, Any]:
        """For the dashboard: stopped, starting, running, stopping or crashed."""
        process = self._process
        state: dict[str, Any] = {
            "state": self._state,
            "pid": process.pid if process else None,
            "exit_code": self._exit_code,
        }
        if self._state != "running":
            state["log"] = list(self._log)
        return state

    def run(self) -> None:
        """Start the child and serve until Ctrl+C, then stop it and exit."""
        print(f"Dashboard: {self.url}")
        print("Ctrl+C to stop.")
        self.start()
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            # Shutting down is bounded by STOP_TIMEOUT, so don't let a second
            # Ctrl+C cut it short and orphan the child.
            signal.signal(signal.SIGINT, signal.SIG_IGN)
            self.stop()
            self.dashboard.close()

    def start(self) -> None:
        with self._lock:
            if self._process and self._process.poll() is None:
                return
            self._log.clear()
            self._exit_code = None
            self._stopping = False
            process = subprocess.Popen(
                self.command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
                # Its own session, so a terminal Ctrl+C reaches only the
                # supervisor, which then stops it in order.
                start_new_session=True,
                env={
                    **os.environ,
                    "PYTHONUNBUFFERED": "1",
                    SETTINGS_ENV: json.dumps(self.settings.current.to_dict()),
                },
            )
            self._process = process
            self._set_state("starting")
            threading.Thread(target=self._watch, args=(process,), daemon=True).start()

    def stop(self) -> None:
        """Ask the child to stop, and kill it if it hasn't within STOP_TIMEOUT."""
        with self._lock:
            process = self._process
            if not process or process.poll() is not None:
                return
            self._stopping = True
            self._set_state("stopping")
            process.terminate()
            try:
                process.wait(STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                self._echo(f"Didn't stop within {STOP_TIMEOUT:g} s, killing it.")
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()

    def restart(self) -> None:
        with self._lock:
            self.stop()
            self.start()

    def _control(self, request: dict[str, Any]) -> dict[str, Any]:
        actions: dict[str, Callable[[], None]] = {
            "start": self.start,
            "stop": self.stop,
            "restart": self.restart,
        }
        action = actions.get(request.get("action"))  # type: ignore[arg-type]
        if action is None:
            raise ValueError(f"action must be one of {', '.join(actions)}")
        action()
        return self.state()

    def _change_settings(self, changes: dict[str, Any]) -> dict[str, Any]:
        updated = self.settings.update(changes)
        self._send_settings()
        return updated.to_dict()

    def _send_settings(self) -> None:
        with self._lock:
            process = self._process
            if not process or not process.stdin:
                return
            try:
                process.stdin.write(json.dumps(self.settings.current.to_dict()) + "\n")
                process.stdin.flush()
            except (OSError, ValueError):  # ValueError: pipe already closed
                pass  # it's exiting; the watcher reports that

    def _set_state(self, state: str) -> None:
        self._state = state
        code = f" (exit code {self._exit_code})" if state == "crashed" else ""
        self._echo(f"Control loop {state}{code}.")
        self.dashboard.publish({"process": self.state()}, force=True)

    def _echo(self, line: str) -> None:
        """Print over the status line, and keep the line for the dashboard."""
        print(f"\r\033[K{line}", flush=True)
        self._log.append(line)

    def _watch(self, process: subprocess.Popen[str]) -> None:
        """Forward the child's snapshots and output until it exits."""
        assert process.stdout and process.stderr
        output = threading.Thread(
            target=self._read_output, args=(process, process.stderr), daemon=True
        )
        output.start()
        for line in process.stdout:
            if process is not self._process:
                continue
            try:
                snapshot = json.loads(line)
            except ValueError:
                snapshot = None
            if not isinstance(snapshot, dict) or "joints" not in snapshot:
                self._echo(line.rstrip("\n"))  # printed before the child's Link
                continue
            if self._state == "starting":
                self._set_state("running")
            snapshot["process"] = self.state()
            self.dashboard.publish(snapshot)
            now = time.perf_counter()
            if self._state == "running" and now - self._printed >= PRINT_INTERVAL:
                self._printed = now
                print(f"\r{status_line(snapshot)}", end="", flush=True)
        code = process.wait()
        output.join(timeout=1)
        with self._lock:
            for pipe in (process.stdin, process.stdout, process.stderr):
                if pipe:
                    pipe.close()
        if process is self._process:
            self._exit_code = code
            self._set_state("stopped" if self._stopping or code == 0 else "crashed")

    def _read_output(self, process: subprocess.Popen[str], stream: IO[str]) -> None:
        for line in stream:
            if process is not self._process:
                continue
            self._echo(line.rstrip("\n"))
            if self._state != "running":
                self.dashboard.publish({"process": self.state()}, force=True)
