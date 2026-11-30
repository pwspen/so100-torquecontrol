# Start, stop and restart from the dashboard

`uv run main.py` (and `demo`) runs as a small supervisor (`supervisor.py`). It
serves the dashboard and runs the control loop in a child process,
`main.py <command> ... --supervised`. The dashboard's buttons:

- **Stop** sends the child SIGTERM. The loop finishes its cycle, disconnects the
  arms and exits. **Disconnecting turns the follower's torque off, so it goes
  limp**; put it somewhere safe first. A child still running after 5 s
  (`STOP_TIMEOUT`) is killed, and then the servos keep their last goal.
- **Start** runs a new child.
- **Restart** is Stop then Start. The child is a fresh Python process, so it
  loads the newest code in every file it imports. The supervisor's own code
  (`supervisor.py`, `dashboard.py`, `settings.py` validation, the 3D model) only
  changes when you rerun `main.py`. `dashboard.js` and `viewer.js` are re-read
  on every page load.

If the child exits on its own, e.g. a syntax error or an unplugged arm, the
dashboard shows "crashed" and the last 40 lines it printed. Fix it and press
Start. Settings changed in the dashboard live in the supervisor and are sent to
each new child, so they survive a restart. `--log` appends, so a restart doesn't
wipe the CSV.

**Ctrl+C** in the terminal stops the child as Stop does, then exits. The child
runs in its own session, so the terminal's Ctrl+C reaches only the supervisor,
which shuts things down in order. If the supervisor dies anyway, the child sees
its stdin close and stops by itself. "Can't serve the dashboard on port 8000"
means another `main.py` still has it.

Pipes: the child writes snapshots as JSON lines on stdout (at most 20 a second).
It gets its starting settings in the `ROBOT_SETTINGS` environment variable and
changes as JSON lines on stdin, read in the background so the loop never waits
on them. Its prints go to stderr, and any stdout line that isn't a snapshot is
shown as output too. The supervisor echoes both to the terminal.

Nothing in the child may prompt, since its stdin is the settings pipe. lerobot
prompts on connect when the motors don't match the calibration file, which
happens after a killed run leaves the gripper's limits widened
([gripper.md](control/gripper.md)). `connect` in `main.py` writes the file to the motors
instead, as pressing Enter there would. With no calibration file it exits and
asks you to run `calibrate`. Each snapshot the dashboard streams carries `process` (state, pid,
exit code, and the output while not running) and `pose`, the joint angles for
the [3D view](dashboard/viewer.md), which the supervisor serves, so it outlives the child.

`--no-dashboard` skips the supervisor and runs the loop in the terminal process,
where the first Ctrl+C stops it cleanly and a second one ends it at once.
Either way the terminal status line updates twice a second, not every cycle.
Tests: `uv run python -m unittest supervisor_test`.
