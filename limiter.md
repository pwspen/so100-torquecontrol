# Load limiter

A follower joint that's blocked keeps getting the leader's position, so the
STS3215's position loop pushes at full torque. After a few seconds the servo's own
overload protection trips (`Status` bit 5) and drops its output to
`Overload_Torque` (lerobot sets 25% on the gripper). `limiter.py` stops chasing
the leader before that happens.

Each cycle, per joint, using the previous cycle's `Present_Load`:

- **Usage** is |load| divided by the lower of `Torque_Limit` and `Max_Torque_Limit`,
  the same number the dashboard shows.
- `Present_Load` is the servo's drive effort, not torque. A fast free move falls
  behind its goal and reads near 100% too, so load alone can't tell a move from a
  push. A joint counts as **stalled** while it moves toward its goal slower than
  30 units/s (°/s, or %/s for the gripper), measured from consecutive positions.
- Seconds spent stalled over the target (`--load-limit`, default 95%) accumulate
  and drain at the same rate otherwise. Once they reach `--stall-time` (default
  0.25 s, well short of the servo's overload delay), the joint gets a **hold**: the side it's
  pushing toward, and how far past the current position the goal may go on that
  side. While usage stays above the target, that allowed lead
  shrinks by 15% each cycle. The servo's torque follows goal − position, so this
  brings the load down.
- Between target − 5% and the target, the lead stays put. Below that, it grows back
  by 18 units/s. The hold is released once the leader is back inside the
  allowed lead, or once the joint moves toward its goal faster than the stall
  speed, since whatever blocked it has given way.
- The goal is only capped on the pushing side. Moving the leader back always
  passes straight through.

The leader's position is kept as `target` in the snapshot and in the CSV, the
goal actually sent as `goal`, and `limited` marks a held joint. The dashboard
labels a held joint in orange and shows how far it's held back in the panel.

A real stall saturates a joint for the stall time before the hold catches it,
and brief bumps (tapping something, jaws first touching) never start one. `--load-limit 0`
turns the limiter off. `--grip-limit` gives the gripper its own target, see
[gripper.md](gripper.md). `uv run main.py demo` puts a fake obstacle at 20° on the
elbow so you can watch it hold. Tests: `uv run python -m unittest limiter_test`.
