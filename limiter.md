# Load limiter

A follower joint that's blocked keeps getting the leader's position, so the
STS3215's position loop pushes at full torque. After a few seconds the servo's own
overload protection trips (`Status` bit 5) and drops its output to
`Overload_Torque` (lerobot sets 25% on the gripper). `limiter.py` stops chasing
the leader before that happens.

Each cycle, per joint, using the previous cycle's `Present_Load`:

- **Usage** is |load| divided by the lower of `Torque_Limit` and `Max_Torque_Limit`,
  the same number the dashboard shows.
- When usage goes above the target (`--load-limit`, default 95%), the joint gets a
  **hold**: the side it's pushing toward, and how far past the current position the
  goal may go on that side. While usage stays above the target, that allowed lead
  shrinks by 15% each cycle. The servo's torque follows goal − position, so this
  brings the load down.
- Between target − 5% and the target, the lead stays put. Below that, it grows back
  by 0.3° per cycle. The hold is released once the leader is back inside the
  allowed lead.
- The goal is only capped on the pushing side. Moving the leader back always
  passes straight through.

The leader's position is kept as `target` in the snapshot and in the CSV, the
goal actually sent as `goal`, and `limited` marks a held joint. The dashboard
labels a held joint in orange and shows how far it's held back in the panel.

A sudden big jump can still saturate a joint for a few cycles before the hold
catches it. That's well short of the servo's overload delay. `--load-limit 0`
turns the limiter off. `--grip-limit` gives the gripper its own target, see
[gripper.md](gripper.md). `uv run main.py demo` puts a fake obstacle at 20° on the
elbow so you can watch it hold. Tests: `uv run python -m unittest limiter_test`.
