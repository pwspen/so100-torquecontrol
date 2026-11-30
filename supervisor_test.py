import contextlib
import io
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

import supervisor
from control.settings import LiveSettings, Settings
from supervisor import Supervisor

MAIN = str(Path(__file__).with_name("main.py"))
DEMO = [sys.executable, MAIN, "demo", "--no-viewer", "--supervised"]


class SupervisorTest(unittest.TestCase):
    def start(self, command: list[str]) -> Supervisor:
        self.settings = LiveSettings(Settings(fps=60, load_limit=95, grip_limit=None))
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        sup = Supervisor(command, self.settings, 0)
        self.addCleanup(sup.dashboard.close)
        self.addCleanup(sup.stop)
        sup.start()
        return sup

    def wait_for(self, sup: Supervisor, state: str, timeout: float = 20) -> None:
        deadline = time.monotonic() + timeout
        while sup.state()["state"] != state:
            if time.monotonic() > deadline:
                self.fail(f"still {sup.state()} after {timeout} s, wanted {state}")
            time.sleep(0.05)

    def test_runs_stops_and_restarts_the_demo(self) -> None:
        sup = self.start(DEMO)
        self.wait_for(sup, "running")
        first = sup.state()["pid"]
        sup.restart()
        self.wait_for(sup, "running")
        self.assertNotEqual(sup.state()["pid"], first)
        sup.stop()
        self.wait_for(sup, "stopped")
        self.assertEqual(sup.state()["exit_code"], 0)
        sup.start()
        self.wait_for(sup, "running")

    def test_crash_keeps_its_output(self) -> None:
        sup = self.start([sys.executable, "-c", "import sys; sys.exit('boom')"])
        self.wait_for(sup, "crashed")
        state = sup.state()
        self.assertEqual(state["exit_code"], 1)
        self.assertIn("boom", state["log"])

    def test_shows_stray_output_and_passes_settings(self) -> None:
        script = "import os; print('hello'); print(os.environ['ROBOT_SETTINGS'])"
        sup = self.start([sys.executable, "-c", script])
        self.wait_for(sup, "stopped")
        log = sup.state()["log"]
        self.assertIn("hello", log)
        self.assertTrue(any('"fps": 60' in line for line in log), log)

    def test_kills_a_child_that_ignores_stop(self) -> None:
        stubborn = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('up', flush=True, file=__import__('sys').stderr); time.sleep(60)"
        with mock.patch.object(supervisor, "STOP_TIMEOUT", 0.5):
            sup = self.start([sys.executable, "-c", stubborn])
            deadline = time.monotonic() + 10
            while "up" not in sup.state()["log"] and time.monotonic() < deadline:
                time.sleep(0.05)
            started = time.monotonic()
            sup.stop()
            self.assertLess(time.monotonic() - started, 3)
            self.wait_for(sup, "stopped")


if __name__ == "__main__":
    unittest.main()
