# 3D view

`viewer.py` streams the follower to [Rerun](https://rerun.io)'s web viewer, which the
[dashboard](dashboard.md) embeds in an iframe. The viewer is served on the
dashboard's port + 1 and its data stream on port + 2 (8001 and 8002 by default).
`--no-viewer` turns it off. If it can't start, the dashboard runs without it.
Unlike the dashboard, Rerun 0.43 can't be told which address to bind: both ports
listen on all interfaces, so anyone on your network can watch the arm (read-only).
Use `--no-viewer` on untrusted networks.

- **Model:** the SO-100 URDF and STL meshes from
  [TheRobotStudio/SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100), at the
  commit pinned in `COMMIT`. They're downloaded on first run (about 3 MB) into
  `~/.cache/robot/`, not committed. Collision meshes are hidden.
- **Pose:** each joint is set from the follower's position 20 times a second.
  lerobot reports degrees from the middle of the calibrated range (gripper 0–100 %
  open), and the URDF wants radians from its own zero. `POSE` in `viewer.py` maps
  one to the other as a sign plus the URDF angle at lerobot 0. It starts at the
  middle of the URDF limits and has not been checked against the real arm yet. If
  a joint turns the wrong way or sits offset, fix its entry there. `GRIPPER_RANGE`
  does the same for the jaw.
- **Load:** the servo that drives each joint (the motor mesh in the joint's parent
  link) is tinted by load, in 5 % steps, on the dashboard's colour scale. The
  URDF's own colours are logged as static, so the tint is static too. It shows the
  current load and doesn't scrub with the timeline. The pose does scrub.

Rerun's panels start collapsed. The timeline at the bottom scrubs back through
the session, and the top-right buttons open Rerun's own panels. This view shows
only the follower, not the leader.
