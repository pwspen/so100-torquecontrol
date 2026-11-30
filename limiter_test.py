import unittest

from demo import OBSTACLE, DemoBus
from limiter import Limiter, usage
from telemetry import Telemetry


def joint(load: float) -> dict[str, float]:
    return {"load": load, "torque_limit": 100, "max_torque_limit": 100}


class LimiterTest(unittest.TestCase):
    def test_passes_through_under_target(self) -> None:
        limiter = Limiter(0.95)
        goal = limiter.limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(50)})
        self.assertEqual(goal, {"a.pos": 10})
        self.assertFalse(limiter.holds)

    def test_disabled(self) -> None:
        goal = Limiter(0).limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(100)})
        self.assertEqual(goal, {"a.pos": 10})

    def test_holds_push_but_lets_leader_back_off(self) -> None:
        limiter = Limiter(0.95)
        limiter.limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(50)})
        goal = limiter.limit({"a.pos": 0}, {"a.pos": 20}, {"a": joint(100)})
        self.assertLess(goal["a.pos"], 10)
        self.assertIn("a", limiter.holds)
        goal = limiter.limit({"a.pos": 0}, {"a.pos": -5}, {"a": joint(100)})
        self.assertEqual(goal["a.pos"], -5)

    def test_releases_once_leader_is_inside_cap(self) -> None:
        limiter = Limiter(0.95)
        limiter.limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(100)})
        limiter.limit({"a.pos": 0}, {"a.pos": 0.1}, {"a": joint(10)})
        self.assertFalse(limiter.holds)

    def test_usage_uses_lower_limit(self) -> None:
        self.assertEqual(usage({"load": -25, "torque_limit": 50}), 0.5)

    def test_demo_elbow_settles_under_target(self) -> None:
        bus = DemoBus()
        telemetry = Telemetry(bus)
        limiter = Limiter(0.95)
        peak = 0.0
        for cycle in range(2000):
            position, target = bus.read()
            # Push the elbow hard into the obstacle.
            target["elbow_flex.pos"] = OBSTACLE + 30
            goal = bus.send(limiter.limit(position, target, telemetry.joints))
            snapshot = telemetry.poll(position, target, goal, limiter.holds)
            # The first jump saturates for a few cycles, far shorter than the
            # servo's overload delay; after that it must stay under the target.
            if cycle > 30:
                peak = max(peak, usage(snapshot["joints"]["elbow_flex"]))
        self.assertIn("elbow_flex", limiter.holds)
        self.assertLessEqual(peak, 0.95)
        self.assertGreater(peak, 0.85)


if __name__ == "__main__":
    unittest.main()
