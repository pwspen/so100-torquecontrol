# Gripper squeeze

lerobot maps each gripper's calibrated range to 0–100 and clamps the follower's
goal to it. Calibration also writes that range into the servo's
`Min/Max_Position_Limit`. A fully closed leader therefore sends the follower
exactly to where its jaws met during calibration, so it never squeezes.

During teleop, `gripper.py` moves the follower gripper's closed end (normalized 0:
`range_min`, or `range_max` if its drive mode is inverted) further out by
`--grip-overshoot` % of its range (default 10, `0` turns it off). It updates both
the bus's in-memory calibration and the servo's position limits. The open end is
unchanged. Closing the leader now drives the follower jaws into each other or
into the object, and the [load limiter](limiter.md) holds the grip:

- `--grip-limit PCT` sets the grip force as % of the gripper's torque limit
  (lerobot sets that to 50% of max torque). It defaults to `--load-limit`. It
  only applies once the jaws stop moving, so opening and closing fast isn't
  slowed down.
- Follower gripper positions read slightly higher than before, since 0 now sits
  past the contact point.

The calibration file is never changed. The servo limits are put back when teleop
exits. If it dies without that (power loss, unplugged cable), the next connect
sees the mismatch and lerobot asks whether to keep the calibration file. Keep
it, and lerobot writes the file's limits back.

The demo closes its gripper on an object at 15%. Tests:
`uv run python -m unittest gripper_test`.
