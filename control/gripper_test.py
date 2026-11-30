import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from lerobot.motors import MotorCalibration

from control.demo import GRASP, DemoBus
from control.gripper import GRIPPER, overshoot
from control.limiter import Limiter, usage
from control.telemetry import Telemetry


class FakeBus:
    def __init__(self, drive_mode: int) -> None:
        self.calibration = {
            GRIPPER: MotorCalibration(6, drive_mode, 0, 2000, 3000),
            "elbow_flex": MotorCalibration(3, 0, 0, 1000, 3000),
        }
        self.limits: dict[str, tuple[int, int]] = {}

    @contextmanager
    def torque_disabled(self, motors: list[str]) -> Iterator[None]:
        yield

    def write_calibration(
        self, calibration_dict: dict[str, Any], cache: bool = True
    ) -> None:
        for motor, c in calibration_dict.items():
            self.limits[motor] = (c.range_min, c.range_max)


class OvershootTest(unittest.TestCase):
    def test_extends_min_and_restores(self) -> None:
        bus = FakeBus(drive_mode=0)
        with overshoot(bus, 0.1):
            self.assertEqual(bus.limits[GRIPPER], (1900, 3000))
            self.assertEqual(bus.calibration[GRIPPER].range_min, 1900)
            self.assertEqual(bus.calibration["elbow_flex"].range_min, 1000)
        self.assertEqual(bus.limits[GRIPPER], (2000, 3000))
        self.assertEqual(bus.calibration[GRIPPER].range_min, 2000)

    def test_inverted_extends_max(self) -> None:
        bus = FakeBus(drive_mode=1)
        with overshoot(bus, 0.1):
            self.assertEqual(bus.limits[GRIPPER], (2000, 3100))

    def test_zero_writes_nothing(self) -> None:
        bus = FakeBus(drive_mode=0)
        with overshoot(bus, 0):
            pass
        self.assertFalse(bus.limits)


class GripLimitTest(unittest.TestCase):
    def test_demo_grip_held_under_own_limit(self) -> None:
        bus = DemoBus()
        telemetry = Telemetry(bus)
        limiter = Limiter(0.95, {GRIPPER: 0.5})
        peak = 0.0
        for cycle in range(1000):
            position, target = bus.read()
            target["gripper.pos"] = 0.0  # leader fully closed on the object
            goal = bus.send(limiter.limit(position, target, telemetry.joints, 1 / 60))
            snapshot = telemetry.poll(position, target, goal, limiter.holds)
            if cycle > 60:
                peak = max(peak, usage(snapshot["joints"][GRIPPER]))
        self.assertIn(GRIPPER, limiter.holds)
        self.assertEqual(bus.read()[0]["gripper.pos"], GRASP)
        self.assertLessEqual(peak, 0.5)
        self.assertGreater(peak, 0.4)


if __name__ == "__main__":
    unittest.main()
