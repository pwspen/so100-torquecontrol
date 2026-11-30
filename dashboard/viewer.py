"""The files behind the dashboard's 3D view of the follower, and its joint angles.

The SO-100 URDF and meshes (from TheRobotStudio/SO-ARM100) and three.js are
downloaded once at pinned versions. The URDF is turned into `model.json` for
viewer.js, which poses it from the `pose` each snapshot carries. See viewer.md.
"""

import json
import math
import re
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from pathlib import Path
from typing import Any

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
THREE = "0.187.0"
THREE_SOURCE = f"https://cdn.jsdelivr.net/npm/three@{THREE}"
THREE_CACHE = Path.home() / ".cache" / "robot" / f"three-{THREE}"
# Served path under /three/ -> path in the three package.
THREE_FILES = {
    "three.module.js": "build/three.module.js",
    "three.core.js": "build/three.core.js",
    "addons/STLLoader.js": "examples/jsm/loaders/STLLoader.js",
    "addons/OrbitControls.js": "examples/jsm/controls/OrbitControls.js",
}
# lerobot reports degrees from the middle of each joint's calibrated range (the
# gripper 0-100 % open); the URDF wants radians from its own zero. Per joint:
# (sign, URDF angle at lerobot 0). Starts at the middle of the URDF limits, tune
# against the real arm. shoulder_pan's sign is checked: the URDF turns the other way.
POSE: dict[str, tuple[float, float]] = {
    "shoulder_pan": (-1.0, 0.0),
    "shoulder_lift": (1.0, 1.75),
    "elbow_flex": (1.0, -1.57),
    "wrist_flex": (1.0, -0.65),
    "wrist_roll": (1.0, 0.0),
}
GRIPPER_RANGE = (0.0, 1.7)  # URDF jaw angle at 0 % and 100 % open


def angle(joint: str, position: float) -> float:
    """URDF joint angle in radians for a lerobot position."""
    if joint == "gripper":
        closed, open_ = GRIPPER_RANGE
        return closed + (open_ - closed) * position / 100
    sign, zero = POSE[joint]
    return zero + sign * math.radians(position)


def pose(joints: Mapping[str, Mapping[str, Any]]) -> dict[str, float]:
    """URDF angles of the snapshot's joints that have a position."""
    return {
        name: angle(name, data["position"])
        for name, data in joints.items()
        if (name in POSE or name == "gripper") and data.get("position") is not None
    }


def _fetch(url: str, path: Path) -> None:
    if path.exists():
        return
    print(f"Downloading 3D view: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(url, timeout=30) as response:
        data = response.read()
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    part.rename(path)


def _numbers(element: ET.Element | None, key: str, default: str) -> list[float]:
    value = default if element is None else element.get(key, default)
    return [float(v) for v in value.split()]


def model(urdf: str) -> dict[str, Any]:
    """The URDF's links (their visual meshes and colours) and joints, for viewer.js."""
    # Some <collision> blocks are closed by </visual>, which isn't XML, and
    # collisions aren't drawn anyway.
    urdf = re.sub(r"<collision>.*?</(?:collision|visual)>", "", urdf, flags=re.DOTALL)
    robot = ET.fromstring(urdf)
    colors = {
        m.get("name"): _numbers(m.find("color"), "rgba", "0.5 0.5 0.5 1")[:3]
        for m in robot.findall("material")
    }
    links: dict[str, list[dict[str, Any]]] = {}
    for link in robot.findall("link"):
        visuals = links.setdefault(link.get("name", ""), [])
        for visual in link.findall("visual"):
            mesh = visual.find("geometry/mesh")
            if mesh is None:
                continue
            # A material either has its own colour or names one of the robot's.
            material = visual.find("material")
            color = material.find("color") if material is not None else None
            origin = visual.find("origin")
            visuals.append(
                {
                    "mesh": mesh.get("filename"),
                    "color": _numbers(color, "rgba", "")[:3]
                    if color is not None
                    else colors.get(
                        material.get("name") if material is not None else None,
                        [0.5, 0.5, 0.5],
                    ),
                    "xyz": _numbers(origin, "xyz", "0 0 0"),
                    "rpy": _numbers(origin, "rpy", "0 0 0"),
                }
            )
    joints = [
        {
            "name": joint.get("name"),
            "type": joint.get("type"),
            "parent": joint.find("parent").get("link"),  # type: ignore[union-attr]
            "child": joint.find("child").get("link"),  # type: ignore[union-attr]
            "xyz": _numbers(joint.find("origin"), "xyz", "0 0 0"),
            "rpy": _numbers(joint.find("origin"), "rpy", "0 0 0"),
            "axis": _numbers(joint.find("axis"), "xyz", "1 0 0"),
        }
        for joint in robot.findall("joint")
    ]
    children = {joint["child"] for joint in joints}
    root = next(name for name in links if name not in children)
    return {"root": root, "links": links, "joints": joints}


def files() -> dict[str, Path]:
    """Download what's missing and return the dashboard path of each file."""
    _fetch(f"{SOURCE}/so100.urdf", CACHE / "so100.urdf")
    served = {"/model.json": CACHE / "model.json"}
    for mesh in MESHES:
        name = f"assets/{mesh}.stl"
        _fetch(f"{SOURCE}/{name}", CACHE / name)
        served[f"/model/{name}"] = CACHE / name
    for name, source in THREE_FILES.items():
        _fetch(f"{THREE_SOURCE}/{source}", THREE_CACHE / name)
        served[f"/three/{name}"] = THREE_CACHE / name
    text = json.dumps(model((CACHE / "so100.urdf").read_text()))
    (CACHE / "model.json").write_text(text)
    return served
