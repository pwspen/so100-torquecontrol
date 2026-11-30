"""Read load, current and health registers from the follower's STS3215 servos.

lerobot only reads `Present_Position`. The servos also report load, current,
temperature, voltage, speed and alarm flags; this module reads those alongside
the teleop loop without slowing it much: load every cycle, the rest one register
per cycle in rotation.
"""

import time
from collections.abc import Collection, Mapping
from typing import Any, Protocol

# Register -> (snapshot key, scale to engineering units).
FAST = {"Present_Load": ("load", 0.1)}  # % of max torque, signed by direction
SLOW = {
    "Present_Current": ("current", 6.5),  # mA
    "Present_Temperature": ("temperature", 1.0),  # °C
    "Present_Voltage": ("voltage", 0.1),  # V
    "Present_Velocity": ("velocity", 1.0),  # encoder steps/s
    "Status": ("status", 1.0),  # alarm bits, see STATUS_BITS
}
LIMITS = {
    "Torque_Limit": ("torque_limit", 0.1),  # % of max torque, live limit
    "Max_Torque_Limit": ("max_torque_limit", 0.1),  # %
    "Protection_Current": ("protection_current", 6.5),  # mA
    "Overload_Torque": ("overload_torque", 1.0),  # % torque once overloaded
    "Max_Temperature_Limit": ("max_temperature", 1.0),  # °C
}
STATUS_BITS = {
    0: "voltage",
    1: "encoder",
    2: "temperature",
    3: "current",
    5: "overload",
}
# Per-joint columns of the CSV log, in order.
LOG_KEYS = [
    "position",
    "target",
    "goal",
    "limited",
    *(key for key, _ in (*FAST.values(), *SLOW.values())),
]


def log_header(joints: list[str]) -> list[str]:
    return ["t", "hz"] + [f"{joint}.{key}" for joint in joints for key in LOG_KEYS]


def log_row(snapshot: dict[str, Any]) -> list[Any]:
    return [snapshot["t"], snapshot["hz"]] + [
        joint.get(key, "") for joint in snapshot["joints"].values() for key in LOG_KEYS
    ]


def status_line(snapshot: Mapping[str, Any]) -> str:
    """One terminal line: loop rate and each joint's load."""
    loads = " ".join(f"{j.get('load', 0):6.1f}" for j in snapshot["joints"].values())
    return f"{snapshot['hz']:5.1f} Hz  load %: {loads}"


class Bus(Protocol):
    """The part of lerobot's `SerialMotorsBus` telemetry needs."""

    @property
    def motors(self) -> Mapping[str, Any]: ...

    def sync_read(
        self, data_name: str, *, normalize: bool = True
    ) -> dict[str, Any]: ...


def _rounded(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def alarms(status: float | None) -> list[str]:
    """Names of the alarm bits set in a `Status` value."""
    if not status:
        return []
    return [name for bit, name in STATUS_BITS.items() if int(status) & (1 << bit)]


class Telemetry:
    def __init__(self, bus: Bus) -> None:
        self.bus = bus
        self.joints: dict[str, dict[str, Any]] = {motor: {} for motor in bus.motors}
        self._slow = list(SLOW)
        self._next = 0
        self._last = time.perf_counter()
        self._hz = 0.0
        self.errors = 0
        for register, (key, scale) in LIMITS.items():
            self._read(register, key, scale)

    def _read(self, register: str, key: str, scale: float) -> None:
        try:
            values = self.bus.sync_read(register, normalize=False)
        except (ConnectionError, RuntimeError):
            # A dropped telemetry read must never stop teleoperation.
            self.errors += 1
            return
        for motor, value in values.items():
            self.joints[motor][key] = round(value * scale, 2)

    def poll(
        self,
        position: dict[str, float],
        target: dict[str, float],
        goal: dict[str, float],
        limited: Collection[str] = (),
    ) -> dict[str, Any]:
        """Read one cycle's worth of registers and return the full snapshot.

        `target` is the leader's position, `goal` what was sent after limiting.
        """
        for register, (key, scale) in FAST.items():
            self._read(register, key, scale)
        register = self._slow[self._next]
        self._read(register, *SLOW[register])
        self._next = (self._next + 1) % len(self._slow)

        for motor, joint in self.joints.items():
            joint["position"] = _rounded(position.get(f"{motor}.pos"))
            joint["target"] = _rounded(target.get(f"{motor}.pos"))
            joint["goal"] = _rounded(goal.get(f"{motor}.pos"))
            joint["limited"] = motor in limited
            joint["alarms"] = alarms(joint.get("status"))

        now = time.perf_counter()
        # Smoothed loop rate, so the readout is legible.
        self._hz += 0.05 * (1 / max(now - self._last, 1e-6) - self._hz)
        self._last = now
        return {
            "t": time.time(),
            "hz": round(self._hz, 1),
            "errors": self.errors,
            "joints": self.joints,
        }
