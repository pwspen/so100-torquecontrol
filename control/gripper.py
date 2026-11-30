"""Let the follower gripper close past where its tips met during calibration.

lerobot clamps the gripper goal to its calibrated range, and calibration writes that
range into the servo's position limits. A closed leader therefore sends the follower
to exactly where its jaws touched when calibrated, which is no squeeze at all. This
moves the follower's closed end further out for the session, so the leader closed
pushes the jaws together and the load limiter sets the grip force. See gripper.md.
"""

from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace
from typing import Any, Protocol

GRIPPER = "gripper"
MAX_STEP = 4095  # STS3215: 12-bit encoder


class CalibratedBus(Protocol):
    """The part of lerobot's `SerialMotorsBus` this needs."""

    calibration: dict[str, Any]

    def torque_disabled(self, motors: list[str]) -> AbstractContextManager[None]: ...

    def write_calibration(
        self, calibration_dict: dict[str, Any], cache: bool = True
    ) -> None: ...


def _write(bus: CalibratedBus, calibration: Any) -> None:
    with bus.torque_disabled([GRIPPER]):
        bus.write_calibration({GRIPPER: calibration}, cache=False)
    bus.calibration = {**bus.calibration, GRIPPER: calibration}


@contextmanager
def overshoot(bus: CalibratedBus, fraction: float) -> Iterator[None]:
    """Extend the gripper's closed end (normalized 0) by `fraction` of its range.

    The servo's position limits are put back on exit, so the next connect still
    matches the calibration file.
    """
    original = bus.calibration.get(GRIPPER)
    if not fraction or original is None:
        yield
        return
    steps = round((original.range_max - original.range_min) * fraction)
    # Feetech drive mode is applied in software: inverted, normalized 0 is range_max.
    if original.drive_mode:
        extended = replace(
            original, range_max=min(MAX_STEP, original.range_max + steps)
        )
    else:
        extended = replace(original, range_min=max(0, original.range_min - steps))
    _write(bus, extended)
    try:
        yield
    finally:
        _write(bus, original)
