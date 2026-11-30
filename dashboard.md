# Joint dashboard

`uv run main.py` serves a page at http://127.0.0.1:8000/ while teleoperating
(`--port N` to move it, `--no-dashboard` to skip it). `uv run main.py demo` serves the
same page fed by a fake arm (`demo.py`), so it can be checked without hardware.

- Each follower joint is a circle on a schematic side view of the arm, filled with the
  viridis colormap from 0 to 100% of the joint's torque limit (the lower of
  `Torque_Limit` and `Max_Torque_Limit`), using |`Present_Load`|.
- The outer arc shows each joint's peak usage over the last 30 s (length and colour),
  so a joint that saturated briefly stays visible.
- A red ring marks a joint with a servo alarm; click a joint for a 30 s sparkline of
  signed load against ±limit, and all its registers (see [telemetry.md](telemetry.md)).

History lives in the browser only. To keep it, pass `--log loads.csv`: every loop
cycle is written as one row (`t`, `hz`, then `<joint>.<key>` for position, leader
target, goal, limited, load, current, temperature, voltage, velocity, status). Slow
registers are blank until first read.

`dashboard.py` streams snapshots over Server-Sent Events at most 20 times a second;
`dashboard.js` builds the whole page, since the repo only holds Python/JS sources.
Standard library only, bound to localhost.
