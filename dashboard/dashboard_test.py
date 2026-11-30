import json
import unittest
import urllib.error
import urllib.request

from control.settings import LiveSettings, Settings
from dashboard.dashboard import Dashboard


def live() -> LiveSettings:
    return LiveSettings(Settings(fps=60, load_limit=95, grip_limit=None))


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
