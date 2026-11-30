"""A fake follower bus, so the dashboard can be tried without the arms plugged in.

The fake leader sweeps every joint; the follower's elbow hits an obstacle at
OBSTACLE degrees and the gripper closes on an object at GRASP %, so their load
climbs until the limiter holds them back.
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
TORQUE_LIMIT = {"gripper": 50.0}  # %, as lerobot sets it
GRASP = 15.0  # the gripper can't close past this, in % open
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
            limit = int(10 * TORQUE_LIMIT.get(name, 100.0))
            values[name] = {
                "Present_Load": load,
                "Present_Current": abs(load) // 2,
                "Present_Temperature": 30 + i * 3 + int(abs(wave) * 5),
                "Present_Velocity": int(800 * self._wave(i, t + 0.5)),
                "Torque_Limit": limit,
                "Max_Torque_Limit": limit,
                "Status": 32 if abs(load) >= limit else 0,  # saturated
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
            elif name == "gripper":
                position = max(position, GRASP)
            self._position[key] = position
            # The P loop pushes with the error left after moving; clipped like a servo.
            load = STIFFNESS * (goal[key] - position)
            limit = TORQUE_LIMIT.get(name, 100.0)
            self._load[name] = max(-limit, min(limit, load))
        return goal
