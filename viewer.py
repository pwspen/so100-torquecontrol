"""Stream a 3D model of the follower to Rerun's web viewer, embedded in the dashboard.

The SO-100 URDF and meshes are downloaded once from TheRobotStudio/SO-ARM100 at a
pinned commit. Each joint is posed from the follower's position, and the servo
that drives it is tinted by load, on the same scale as the dashboard. See viewer.md.
"""

import math
import time
import urllib.parse
import urllib.request
from collections.abc import Mapping
from itertools import pairwise
from pathlib import Path
from typing import Any

import rerun as rr
import rerun.blueprint as rrb
from rerun.urdf import UrdfTree

from limiter import usage

COMMIT = "141aea7bcac2744d92998e30268c413202a56f96"
SOURCE = f"https://raw.githubusercontent.com/TheRobotStudio/SO-ARM100/{COMMIT}/Simulation/SO100"
CACHE = Path.home() / ".cache" / "robot" / f"so100-{COMMIT[:7]}"
MESHES = [
    f"{part}{suffix}"
    for part in (
        "Base",
        "Rotation_Pitch",
        "Upper_Arm",
        "Lower_Arm",
        "Wrist_Pitch_Roll",
        "Fixed_Jaw",
    )
    for suffix in ("", "_Motor")
] + ["Moving_Jaw"]
# lerobot reports degrees from the middle of each joint's calibrated range (the
# gripper 0-100 % open); the URDF wants radians from its own zero. Per joint:
# (sign, URDF angle at lerobot 0). Starts at the middle of the URDF limits, tune
# against the real arm.
POSE: dict[str, tuple[float, float]] = {
    "shoulder_pan": (1.0, 0.0),
    "shoulder_lift": (1.0, 1.75),
    "elbow_flex": (1.0, -1.57),
    "wrist_flex": (1.0, -0.65),
    "wrist_roll": (1.0, 0.0),
}
GRIPPER_RANGE = (0.0, 1.7)  # URDF jaw angle at 0 % and 100 % open
# Load colour stops, shared with dashboard.js: idle grey, working amber, limit red.
STOPS = [(0.0, (90, 90, 90)), (0.5, (240, 180, 40)), (1.0, (230, 50, 50))]
INTERVAL = 1 / 20  # s between viewer updates


def load_color(fraction: float) -> tuple[int, int, int]:
    fraction = min(1.0, max(0.0, fraction))
    for (a, low), (b, high) in pairwise(STOPS):
        if fraction <= b:
            f = (fraction - a) / (b - a)
            return tuple(round(lo + (hi - lo) * f) for lo, hi in zip(low, high))  # type: ignore[return-value]
    return STOPS[-1][1]


def angle(joint: str, position: float) -> float:
    """URDF joint angle in radians for a lerobot position."""
    if joint == "gripper":
        closed, open_ = GRIPPER_RANGE
        return closed + (open_ - closed) * position / 100
    sign, zero = POSE[joint]
    return zero + sign * math.radians(position)


def download() -> Path:
    """Fetch the URDF and meshes into the cache, once."""
    urdf = CACHE / "so100.urdf"
    for name in ["so100.urdf", *(f"assets/{mesh}.stl" for mesh in MESHES)]:
        path = CACHE / name
        if not path.exists():
            print(f"Downloading 3D model: {name}")
            path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(f"{SOURCE}/{name}", timeout=30) as response:
                data = response.read()
            path.with_suffix(".part").write_bytes(data)
            path.with_suffix(".part").rename(path)
    return urdf


class Viewer:
    def __init__(self, port: int, grpc_port: int) -> None:
        tree = UrdfTree.from_file_path(download())
        rr.init("so100")
        stream = rr.serve_grpc(grpc_port=grpc_port)
        rr.send_blueprint(self._blueprint())
        rr.serve_web_viewer(web_port=port, open_browser=False, connect_to=stream)
        tree.log_urdf_to_recording()
        self._joints = {j.name: j for j in tree.joints() if j.joint_type != "fixed"}
        # Each link's second visual is the servo that drives the joint below it.
        self._servos = {
            name: tree.get_visual_geometry_paths(joint.parent_link)[-1]
            for name, joint in self._joints.items()
        }
        self._tints: dict[str, tuple[int, int, int]] = {}
        self._logged = 0.0
        self.url = f"http://127.0.0.1:{port}/?url={urllib.parse.quote(stream, safe='')}"

    @staticmethod
    def _blueprint() -> rrb.Blueprint:
        return rrb.Blueprint(
            rrb.Spatial3DView(
                origin="/",
                name="Follower",
                contents=["+ /**", "- /so_arm100/collision_geometries/**"],
            ),
            collapse_panels=True,
        )

    def publish(self, snapshot: Mapping[str, Any]) -> None:
        now = time.perf_counter()
        if now - self._logged < INTERVAL:
            return
        self._logged = now
        rr.set_time("time", timestamp=snapshot["t"])
        for name, data in snapshot["joints"].items():
            joint = self._joints.get(name)
            if joint is None:
                continue
            if data.get("position") is not None:
                rr.log(
                    f"joints/{name}",
                    joint.compute_transform(angle(name, data["position"]), clamp=False),
                )
            # Static, because the URDF's own colour is static and would win.
            # In 5 % steps, so a slowly drifting load doesn't resend it every update.
            tint = load_color(round(usage(data) * 20) / 20)
            if self._tints.get(name) != tint:
                self._tints[name] = tint
                rr.log(
                    self._servos[name],
                    rr.Asset3D.from_fields(albedo_factor=tint),
                    static=True,
                )
