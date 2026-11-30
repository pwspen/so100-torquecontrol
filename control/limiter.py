"""Hold each follower joint's load under a target by not chasing the leader into it.

The STS3215's position loop pushes with torque roughly proportional to
goal - position, so a stalled joint fed the leader's position saturates and the
servo's overload protection drops it to `Overload_Torque` after a few seconds.
`Present_Load` is the drive effort, so a fast free move reads high too; only a
joint that stays over the target without moving for `stall_time` gets held. The
limiter then caps how far the goal may lead the position in the direction the
joint is pushing, see limiter.md.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

SHRINK = 0.85  # allowed lead multiplier per cycle while over the target
RECOVER = 18.0  # allowed lead growth once back under, in position units per second
HYSTERESIS = 0.05  # usage must drop this far under the target before recovering
# Slower than this toward the goal counts as stalled, in position units per second.
# Above RECOVER, so a hold creeping its lead back up doesn't look like free motion.
STALL_SPEED = 30.0


def usage(joint: Mapping[str, Any]) -> float:
    """|load| as a fraction of the lower of the live and EEPROM torque limits."""
    limits = [
        v for v in (joint.get("torque_limit"), joint.get("max_torque_limit")) if v
    ]
    limit = min(limits) if limits else 100.0
    return abs(joint.get("load") or 0.0) / limit


@dataclass
class Hold:
    direction: float  # +1 or -1: the side of the position the goal is capped on
    lead: float  # how far past the position the goal may go on that side


class Limiter:
    def __init__(
        self,
        max_usage: float,
        per_joint: Mapping[str, float] | None = None,
        stall_time: float = 0.25,
    ) -> None:
        """Hold joints under `max_usage` (a fraction, 0 disables), or under their
        own value in `per_joint`, once they've been stalled over it for
        `stall_time` seconds."""
        self.max_usage = max_usage
        self.per_joint = dict(per_joint or {})
        self.stall_time = stall_time
        self.holds: dict[str, Hold] = {}
        self.stalled: dict[str, float] = {}  # seconds stalled over target, leaky
        self._goal: dict[str, float] = {}
        self._position: dict[str, float] = {}

    def limit(
        self,
        position: Mapping[str, float],
        target: Mapping[str, float],
        joints: Mapping[str, Mapping[str, Any]],
        dt: float,
    ) -> dict[str, float]:
        """Goal to send, given positions, the leader's targets, last telemetry and
        the seconds since the previous call."""
        goal = dict(target)
        for motor, joint in joints.items():
            key = f"{motor}.pos"
            max_usage = self.per_joint.get(motor, self.max_usage)
            if not max_usage or key not in target or key not in position:
                self.holds.pop(motor, None)
                self.stalled.pop(motor, None)
                continue
            pos = position[key]
            error = target[key] - pos
            lead = self._goal.get(key, target[key]) - pos
            speed = (pos - self._position.get(key, pos)) / dt if dt > 0 else 0.0
            hold = self.holds.get(motor)
            direction = hold.direction if hold else math.copysign(1.0, lead)
            stalled = direction * speed < STALL_SPEED
            used = usage(joint)
            over = used > max_usage and stalled
            stalled_for = self.stalled.get(motor, 0.0)
            stalled_for = stalled_for + dt if over else max(stalled_for - dt, 0.0)
            self.stalled[motor] = stalled_for
            if hold and not stalled:
                # Moving where it was pushing: whatever blocked it has given way.
                del self.holds[motor]
                hold = None
            elif over:
                if hold is None and lead and stalled_for >= self.stall_time:
                    hold = self.holds[motor] = Hold(
                        1.0 if lead > 0 else -1.0, abs(lead)
                    )
                if hold:
                    hold.lead = min(hold.lead, max(hold.direction * lead, 0.0)) * SHRINK
            elif hold and used < max_usage - HYSTERESIS:
                hold.lead += RECOVER * dt
            if hold and hold.direction * error > hold.lead:
                error = hold.direction * hold.lead
            elif hold and used < max_usage - HYSTERESIS:
                # The leader is back inside the cap, nothing left to hold.
                del self.holds[motor]
            goal[key] = pos + error
        self._goal = goal
        self._position = dict(position)
        return goal
