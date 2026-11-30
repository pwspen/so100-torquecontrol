import unittest

from control.demo import OBSTACLE, DemoBus
from control.limiter import Limiter, usage
from control.telemetry import Telemetry

DT = 1 / 60


def joint(load: float) -> dict[str, float]:
    return {"load": load, "torque_limit": 100, "max_torque_limit": 100}


class LimiterTest(unittest.TestCase):
    def test_passes_through_under_target(self) -> None:
        limiter = Limiter(0.95)
        goal = limiter.limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(50)}, DT)
        self.assertEqual(goal, {"a.pos": 10})
        self.assertFalse(limiter.holds)

    def test_disabled(self) -> None:
        goal = Limiter(0).limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(100)}, DT)
        self.assertEqual(goal, {"a.pos": 10})

    def test_holds_push_but_lets_leader_back_off(self) -> None:
        limiter = Limiter(0.95, stall_time=0)
        limiter.limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(50)}, DT)
        goal = limiter.limit({"a.pos": 0}, {"a.pos": 20}, {"a": joint(100)}, DT)
        self.assertLess(goal["a.pos"], 10)
        self.assertIn("a", limiter.holds)
        goal = limiter.limit({"a.pos": 0}, {"a.pos": -5}, {"a": joint(100)}, DT)
        self.assertEqual(goal["a.pos"], -5)

    def test_releases_once_leader_is_inside_cap(self) -> None:
        limiter = Limiter(0.95, stall_time=0)
        limiter.limit({"a.pos": 0}, {"a.pos": 10}, {"a": joint(100)}, DT)
        limiter.limit({"a.pos": 0}, {"a.pos": 0.1}, {"a": joint(10)}, DT)
        self.assertFalse(limiter.holds)

    def test_fast_free_motion_never_holds(self) -> None:
        # Saturated drive while the joint keeps up with a fast leader.
        limiter = Limiter(0.95)
        for cycle in range(120):
            pos = 2.0 * cycle
            limiter.limit({"a.pos": pos}, {"a.pos": pos + 20}, {"a": joint(100)}, DT)
            self.assertFalse(limiter.holds)

    def test_sustained_stall_holds_within_budget(self) -> None:
        limiter = Limiter(0.95, stall_time=0.25)
        cycles = 0
        while not limiter.holds:
            limiter.limit({"a.pos": 0}, {"a.pos": 20}, {"a": joint(100)}, DT)
            cycles += 1
            self.assertLess(cycles, 60)
        self.assertAlmostEqual(cycles * DT, 0.25, delta=DT)

    def test_brief_stalls_drain(self) -> None:
        limiter = Limiter(0.95, stall_time=0.25)
        for _ in range(10):
            for _ in range(10):  # 1/6 s stalled
                limiter.limit({"a.pos": 0}, {"a.pos": 20}, {"a": joint(100)}, DT)
            for _ in range(10):  # 1/6 s free
                limiter.limit({"a.pos": 0}, {"a.pos": 20}, {"a": joint(10)}, DT)
        self.assertFalse(limiter.holds)

    def test_releases_when_joint_breaks_free(self) -> None:
        limiter = Limiter(0.95, stall_time=0)
        limiter.limit({"a.pos": 0}, {"a.pos": 20}, {"a": joint(100)}, DT)
        self.assertIn("a", limiter.holds)
        goal = limiter.limit({"a.pos": 5}, {"a.pos": 20}, {"a": joint(100)}, DT)
        self.assertFalse(limiter.holds)
        self.assertEqual(goal["a.pos"], 20)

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
            goal = bus.send(limiter.limit(position, target, telemetry.joints, DT))
            snapshot = telemetry.poll(position, target, goal, limiter.holds)
            # The first jump saturates for the stall time and a few cycles more,
            # far shorter than the servo's overload delay; then it must stay under.
            if cycle > 60:
                peak = max(peak, usage(snapshot["joints"]["elbow_flex"]))
        self.assertIn("elbow_flex", limiter.holds)
        self.assertLessEqual(peak, 0.95)
        self.assertGreater(peak, 0.85)


if __name__ == "__main__":
    unittest.main()
