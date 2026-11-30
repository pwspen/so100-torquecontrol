"""A fake follower bus, so the dashboard can be tried without the arms plugged in."""

import math
import time
from typing import Any

JOINTS = [
    "shoulder_pan",
    "shoulder_lift",
    "elbow_flex",
    "wrist_flex",
    "wrist_roll",
    "gripper",
]
# Raw register values, as the STS3215 reports them.
CONSTANT = {
    "Protection_Current": 500,
    "Overload_Torque": 80,
    "Max_Temperature_Limit": 70,
    "Present_Voltage": 121,
}


class DemoBus:
    def __init__(self) -> None:
        self.motors = {name: i + 1 for i, name in enumerate(JOINTS)}
        self._start = time.perf_counter()

    def _wave(self, i: int, t: float) -> float:
        return math.sin(t * (0.3 + 0.17 * i) + i)

    def sync_read(self, data_name: str, *, normalize: bool = True) -> dict[str, Any]:
        t = time.perf_counter() - self._start
        values: dict[str, Any] = {}
        for i, name in enumerate(JOINTS):
            wave = self._wave(i, t)
            load = int(1000 * wave * (0.9 if i in (1, 2) else 0.4))
            values[name] = {
                "Present_Load": load,
                "Present_Current": abs(load) // 2,
                "Present_Temperature": 30 + i * 3 + int(abs(wave) * 5),
                "Present_Velocity": int(800 * self._wave(i, t + 0.5)),
                "Torque_Limit": 500 if name == "gripper" else 1000,
                "Max_Torque_Limit": 500 if name == "gripper" else 1000,
                "Status": 32 if abs(load) > 850 else 0,
            }.get(data_name, CONSTANT.get(data_name, 0))
        return values

    def step(self) -> tuple[dict[str, float], dict[str, float]]:
        """Pretend positions and goals, keyed like lerobot's `<joint>.pos`."""
        t = time.perf_counter() - self._start
        position = {f"{n}.pos": 60 * self._wave(i, t) for i, n in enumerate(JOINTS)}
        position["gripper.pos"] = 50 + 50 * self._wave(5, t)
        goal = {key: value + 2 for key, value in position.items()}
        return position, goal
