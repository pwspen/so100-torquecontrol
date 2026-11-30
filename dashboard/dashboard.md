# Joint dashboard

`uv run main.py` serves a page at http://127.0.0.1:8000/ while teleoperating
(`--port N` to move it, `--no-dashboard` to skip it). `uv run main.py demo` serves the
same page fed by a fake arm (`control/demo.py`), so it can be checked without hardware.

The left side is the [3D view](viewer.md). The right side lists the follower's
servos as a chain from base to gripper:

- **Bar and %:** |`Present_Load`| as a share of the joint's torque limit (the lower
  of `Torque_Limit` and `Max_Torque_Limit`). Grey is idle, amber working, red at
  the limit. The 3D servos use the same colours (`STOPS` in `dashboard.js`).
- **White tick:** the peak over the last 30 s, so a brief saturation stays visible.
- **Orange note:** the [load limiter](../control/limiter.md) is holding the joint short of
  the leader, and by how much. **Red note:** a servo alarm.
- Click a servo for a 30 s graph of signed load against ±limit, and its leader
  target, goal, position and registers (see [telemetry.md](../control/telemetry.md)).

History lives in the browser only. To keep it, pass `--log loads.csv`: every loop
cycle is written as one row (`t`, `hz`, then `<joint>.<key>` for position, leader
target, goal, limited, load, current, temperature, voltage, velocity, status). Slow
registers are blank until first read.

`dashboard.py` streams snapshots over Server-Sent Events at most 20 times a second,
and serves the 3D view's downloaded files; `dashboard.js` builds the whole page,
since the repo only holds Python/JS sources. Standard library only, bound to
localhost.

Under the title, **Start / Stop / Restart** control the loop process, with its
output shown when it stops or crashes, see [supervisor.md](../supervisor.md).

The **Settings** form under the servos changes the loop rate, load limit and grip
limit while teleop runs, see [settings.md](../control/settings.md).
