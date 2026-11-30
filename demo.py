"""A fake follower bus, so the dashboard can be tried without the arms plugged in.

The fake leader sweeps every joint; the follower's elbow hits an obstacle at
OBSTACLE degrees, so its load climbs until the limiter holds it back.
"""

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
OBSTACLE = 20.0  # elbow_flex can't go past this, in degrees
STIFFNESS = 8.0  # % load per degree of goal - position, like the servo's P loop
FOLLOW = 0.3  # fraction of the remaining distance moved per cycle


class DemoBus:
    def __init__(self) -> None:
        self.motors = {name: i + 1 for i, name in enumerate(JOINTS)}
        self._start = time.perf_counter()
        self._position = {f"{name}.pos": 0.0 for name in JOINTS}
        self._load = {name: 0.0 for name in JOINTS}

    def _wave(self, i: int, t: float) -> float:
        return math.sin(t * (0.3 + 0.17 * i) + i)

    def sync_read(self, data_name: str, *, normalize: bool = True) -> dict[str, Any]:
        t = time.perf_counter() - self._start
        values: dict[str, Any] = {}
        for i, name in enumerate(JOINTS):
            wave = self._wave(i, t)
            load = int(10 * self._load[name])
            values[name] = {
                "Present_Load": load,
                "Present_Current": abs(load) // 2,
                "Present_Temperature": 30 + i * 3 + int(abs(wave) * 5),
                "Present_Velocity": int(800 * self._wave(i, t + 0.5)),
                "Torque_Limit": 500 if name == "gripper" else 1000,
                "Max_Torque_Limit": 500 if name == "gripper" else 1000,
                "Status": 32 if abs(load) >= 1000 else 0,  # saturated
            }.get(data_name, CONSTANT.get(data_name, 0))
        return values

    def read(self) -> tuple[dict[str, float], dict[str, float]]:
        """Follower positions and leader targets, keyed like lerobot's `<joint>.pos`."""
        t = time.perf_counter() - self._start
        target = {f"{n}.pos": 60 * self._wave(i, t) for i, n in enumerate(JOINTS)}
        target["gripper.pos"] = 50 + 50 * self._wave(5, t)
        return dict(self._position), target

    def send(self, goal: dict[str, float]) -> dict[str, float]:
        """Move toward `goal`, with load from the remaining error, like the servo."""
        for name in JOINTS:
            key = f"{name}.pos"
            position = self._position[key]
            position += FOLLOW * (goal[key] - position)
            if name == "elbow_flex":
                position = min(position, OBSTACLE)
            self._position[key] = position
            # The P loop pushes with the error left after moving; clipped like a servo.
            load = STIFFNESS * (goal[key] - position)
            self._load[name] = max(-100.0, min(100.0, load))
        return goal
