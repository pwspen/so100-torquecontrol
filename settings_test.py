import json
import unittest
import urllib.error
import urllib.request

from dashboard import Dashboard
from settings import LiveSettings, Settings


def live() -> LiveSettings:
    return LiveSettings(Settings(fps=60, load_limit=95, grip_limit=None))


class UpdateTest(unittest.TestCase):
    def test_applies_valid_changes(self) -> None:
        settings = live()
        settings.update({"fps": 30.4, "grip_limit": 40})
        self.assertEqual(settings.current, Settings(30, 95, 40.0))
        settings.update({"stall_time": 0.5})
        self.assertEqual(settings.current.stall_time, 0.5)
        settings.update({"grip_limit": None})
        self.assertIsNone(settings.current.grip_limit)

    def test_rejects_bad_values_and_keeps_current(self) -> None:
        settings = live()
        for changes in (
            {"fps": 0},
            {"load_limit": 120},
            {"stall_time": 5},
            {"load_limit": "high"},
            {"fps": True},
            {"speed": 1},
            {"fps": 30, "load_limit": -1},
        ):
            with self.subTest(changes), self.assertRaises((ValueError, TypeError)):
                settings.update(changes)
        self.assertEqual(settings.current, Settings(60, 95, None))


class PostTest(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = live()
        self.dashboard = Dashboard(
            0, {"/settings": lambda changes: self.settings.update(changes).to_dict()}
        )
        self.addCleanup(self.dashboard.close)

    def post(self, body: bytes) -> tuple[int, dict[str, object]]:
        request = urllib.request.Request(
            f"{self.dashboard.url}settings", data=body, method="POST"
        )
        try:
            with urllib.request.urlopen(request) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def test_post_updates_settings(self) -> None:
        status, body = self.post(b'{"load_limit": 80}')
        self.assertEqual(status, 200)
        self.assertEqual(body["load_limit"], 80)
        self.assertEqual(self.settings.current.load_limit, 80)

    def test_post_reports_errors(self) -> None:
        for request in (b'{"fps": 999}', b"not json", b"[1]"):
            with self.subTest(request):
                status, body = self.post(request)
                self.assertEqual(status, 400)
                self.assertIn("error", body)
        self.assertEqual(self.settings.current.fps, 60)


if __name__ == "__main__":
    unittest.main()
