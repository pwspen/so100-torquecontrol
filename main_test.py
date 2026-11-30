import unittest
from typing import Any, cast
from unittest import mock

from main import connect


def device(calibrated: bool, calibration: dict[str, Any] | None) -> mock.Mock:
    arm = mock.Mock(is_calibrated=calibrated, calibration=calibration, id="follower")
    arm.bus = mock.Mock()
    return arm


class ConnectTest(unittest.TestCase):
    def test_matching_motors_are_left_alone(self) -> None:
        arm = device(True, {"gripper": 1})
        connect(cast(Any, arm))
        arm.connect.assert_called_once_with(calibrate=False)
        arm.bus.write_calibration.assert_not_called()

    def test_mismatch_writes_the_file_without_prompting(self) -> None:
        arm = device(False, {"gripper": 1})
        with mock.patch("builtins.print"), mock.patch("builtins.input") as prompt:
            connect(cast(Any, arm))
        prompt.assert_not_called()
        arm.connect.assert_called_once_with(calibrate=False)
        arm.bus.write_calibration.assert_called_once_with({"gripper": 1})
        arm.configure.assert_called_once()

    def test_no_calibration_file_exits(self) -> None:
        arm = device(False, {})
        with self.assertRaises(SystemExit):
            connect(cast(Any, arm))
        arm.disconnect.assert_called_once()


if __name__ == "__main__":
    unittest.main()
