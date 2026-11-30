"""Hold each follower joint's load under a target by not chasing the leader into it.

The STS3215's position loop pushes with torque roughly proportional to
goal - position, so a stalled joint fed the leader's position saturates and the
servo's overload protection drops it to `Overload_Torque` after a few seconds.
The limiter caps how far the goal may lead the position in the direction the joint
is pushing, see limiter.md.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

SHRINK = 0.85  # allowed lead multiplier per cycle while over the target
RECOVER = 0.3  # allowed lead growth per cycle once back under, in position units
HYSTERESIS = 0.05  # usage must drop this far under the target before recovering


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
        self, max_usage: float, per_joint: Mapping[str, float] | None = None
    ) -> None:
        """Hold joints under `max_usage` (a fraction, 0 disables), or under their
        own value in `per_joint`."""
        self.max_usage = max_usage
        self.per_joint = dict(per_joint or {})
        self.holds: dict[str, Hold] = {}
        self._goal: dict[str, float] = {}

    def limit(
        self,
        position: Mapping[str, float],
        target: Mapping[str, float],
        joints: Mapping[str, Mapping[str, Any]],
    ) -> dict[str, float]:
        """Goal to send, given positions, the leader's targets and last telemetry."""
        goal = dict(target)
        for motor, joint in joints.items():
            key = f"{motor}.pos"
            max_usage = self.per_joint.get(motor, self.max_usage)
            if not max_usage or key not in target or key not in position:
                self.holds.pop(motor, None)
                continue
            pos = position[key]
            error = target[key] - pos
            lead = self._goal.get(key, target[key]) - pos
            hold = self.holds.get(motor)
            used = usage(joint)
            if used > max_usage:
                if hold is None and lead:
                    hold = self.holds[motor] = Hold(
                        1.0 if lead > 0 else -1.0, abs(lead)
                    )
                if hold:
                    hold.lead = min(hold.lead, max(hold.direction * lead, 0.0)) * SHRINK
            elif hold and used < max_usage - HYSTERESIS:
                hold.lead += RECOVER
            if hold and hold.direction * error > hold.lead:
                error = hold.direction * hold.lead
            elif hold and used < max_usage - HYSTERESIS:
                # The leader is back inside the cap, nothing left to hold.
                del self.holds[motor]
            goal[key] = pos + error
        self._goal = goal
        return goal
