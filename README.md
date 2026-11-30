# robot

Teleoperate an SO-100 follower arm from an SO-100 leader arm with [LeRobot](https://github.com/huggingface/lerobot).

```bash
uv run main.py setup      # once: unplug the leader when asked, ports are saved to ports.json
uv run main.py calibrate  # once per arm
uv run main.py            # teleoperate (Ctrl+C to stop), --fps N to change the loop rate
uv run main.py demo       # dashboard with a fake arm, no hardware needed
```

While teleoperating, a dashboard runs at http://127.0.0.1:8000/: a live 3D view of
the follower (see [viewer.md](dashboard/viewer.md)) and the load on each joint (see
[dashboard.md](dashboard/dashboard.md)).
Its buttons stop, start and restart the control loop, which runs as a child
process so a restart loads the latest code (see [supervisor.md](supervisor.md)).

Arms are identified by USB serial number, so replugging or swapping ports is fine.
`ports.json` is machine-specific and not committed. Teleop runs its own loop
on lerobot's SO-100 classes (same calibration files as `lerobot-teleoperate`) so it
can also read servo load and health, see [telemetry.md](control/telemetry.md).
It also keeps each follower joint under `--load-limit` % (default 95) of its torque
limit so the servos' overload protection doesn't trip, see [limiter.md](control/limiter.md).
The follower gripper can close past its calibrated end so it actually grips, with
`--grip-limit` setting the force, see [gripper.md](control/gripper.md).

The code is split into [control/](control/README.md), the arm side of the loop, and
[dashboard/](dashboard/README.md), the web page. `main.py` (commands and the control
loop) and `supervisor.py` (runs the loop as a child process) stay at the root.
Run the tests with `uv run python -m unittest discover -p '*_test.py'`.
