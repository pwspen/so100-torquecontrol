# Live settings

The dashboard's **Settings** form changes these while teleop runs, without a
restart:

| Field | Flag it starts from | Range |
|---|---|---|
| Control loop rate | `--fps` | 1–200 Hz |
| Load limit | `--load-limit` | 0–100 %, 0 turns the [limiter](limiter.md) off |
| Grip limit | `--grip-limit` | 0–100 %, empty uses the load limit, see [gripper.md](gripper.md) |
| Stall time | `--stall-time` | 0–2 s a joint pushes over its limit unmoving before it's held |

**Update** posts the form as JSON to `POST /settings`. `settings.py` checks each
value and either swaps in a whole new `Settings` or rejects the whole request with
a 400 and a reason, which the form shows. The control loop reads the current
settings at the start of every cycle. Every snapshot carries them, so all open
dashboards show the same values, and the orange tick on each bar follows the load
limit. A form someone is editing isn't overwritten until they apply it.

Changes are kept across the dashboard's Restart and last until `main.py` exits.
The next run starts from the command line again. `--grip-overshoot` isn't live, since changing it rewrites the gripper's
position limits with torque off. Tests: `uv run python -m unittest settings_test`.
