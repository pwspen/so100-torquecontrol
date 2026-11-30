# 3D view

`viewer.js` draws the follower with [three.js](https://threejs.org) on the left of
the [dashboard](dashboard.md). It shows only the latest pose, so a page refresh
doesn't replay anything, and it keeps the scene across Stop / Start / Restart of
the control loop, dimmed while there's no live data. Drag to orbit, scroll to zoom,
right-drag to pan. `--no-viewer` turns it off.

- **Files:** `viewer.py` downloads the SO-100 URDF and STL meshes from
  [TheRobotStudio/SO-ARM100](https://github.com/TheRobotStudio/SO-ARM100) at the
  commit pinned in `COMMIT`, and three.js (`THREE`, from jsDelivr) on first run,
  about 5 MB into `~/.cache/robot/`. Nothing is committed. The supervisor serves
  them from the dashboard's own port. If the download fails, the dashboard runs
  without the view.
- **Model:** `viewer.py` turns the URDF into `/model.json`: each link's visual
  meshes and colours, and each joint's origin and axis. It cuts out the
  `<collision>` blocks first, because some of them are closed by `</visual>`,
  which isn't valid XML. `viewer.js` nests each child link in a frame at its
  joint's origin, turned about the joint's axis.
- **Pose:** the control loop adds `pose`, the URDF angle of each joint in radians,
  to every snapshot it sends the dashboard. lerobot reports degrees from the
  middle of the calibrated range (gripper 0–100 % open), and the URDF wants
  radians from its own zero. `POSE` in `viewer.py` maps one to the other as a sign
  plus the URDF angle at lerobot 0. It starts at the middle of the URDF limits.
  Only `shoulder_pan`'s sign has been checked against the real arm, and it's -1.
  If a joint turns the wrong way or sits offset, fix its entry there. `GRIPPER_RANGE` does the same for the jaw.
- **Load:** the servo that drives each joint (the last visual mesh of the joint's
  parent link) is tinted by load, in 5 % steps, with the dashboard's `loadColor`.
  Everything else is drawn half see-through by default, so the servos show
  through. The slider and colour picker at the top left of the view change the
  opacity and colour of those parts, remembered by the browser.

This view shows only the follower, not the leader.
