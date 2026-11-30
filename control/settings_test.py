import unittest

from control.settings import LiveSettings, Settings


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


if __name__ == "__main__":
    unittest.main()
