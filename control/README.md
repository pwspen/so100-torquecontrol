# control

The arm side of teleop: reading servo telemetry, the load limiter, the gripper
overshoot, the live settings the loop reads each step, and a fake arm for the demo.
`main.py` at the root wires these into the control loop.

- Never imports from `dashboard/`, so the loop can run without the web side.
- Tests sit next to the code as `*_test.py`, run all of them from the repo root with
  `uv run python -m unittest discover -p '*_test.py'`.

Topics: [telemetry.md](telemetry.md), [limiter.md](limiter.md),
[gripper.md](gripper.md), [settings.md](settings.md).
