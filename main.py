"""Teleoperate an SO-100 follower arm from an SO-100 leader arm.

Usage:
    uv run main.py setup      # detect which USB port is leader / follower
    uv run main.py calibrate  # calibrate both arms (once)
    uv run main.py            # teleoperate, dashboard at http://127.0.0.1:8000/
    uv run main.py demo       # dashboard with a fake arm, no hardware needed
Options for teleop / demo: --fps N, --port N, --no-dashboard, --no-viewer,
    --log FILE.csv, --load-limit PCT (0 disables), --grip-limit PCT;
    teleop only: --grip-overshoot PCT
"""

import argparse
import csv
import json
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from lerobot.robots.so_follower import SO100Follower, SO100FollowerConfig
from lerobot.teleoperators.so_leader import SO100Leader, SO100LeaderConfig
from lerobot.utils.robot_utils import precise_sleep
from serial.tools import list_ports

from dashboard import Dashboard
from demo import DemoBus
from gripper import GRIPPER, overshoot
from limiter import Limiter
from settings import LiveSettings, Settings
from telemetry import Bus, Telemetry, log_header, log_row
from viewer import Viewer

CONFIG = Path(__file__).with_name("ports.json")
BIN = Path(sys.executable).parent
FOLLOWER_ID = "follower"
LEADER_ID = "leader"


def usb_ports() -> dict[str, str]:
    """Map USB serial number (or device path if the board has none) -> device path."""
    return {
        p.serial_number or p.device: p.device
        for p in list_ports.comports()
        if p.vid is not None
    }


def wait_for(prompt: str) -> None:
    input(f"{prompt} then press Enter... ")
    time.sleep(0.5)


def setup() -> None:
    wait_for("Plug in BOTH arms")
    before = usb_ports()
    if len(before) < 2:
        all_ports = [p.device for p in list_ports.comports()]
        sys.exit(
            f"Expected 2 USB serial ports, found {len(before)}: {list(before.values())}\n"
            f"All serial ports on this machine: {all_ports}\n"
            "Check that this runs on the computer the arms are plugged into, that the\n"
            "USB-C cable carries data (not charge-only), and that each board is powered."
        )

    wait_for("Unplug the LEADER arm's USB cable")
    after = usb_ports()
    gone = set(before) - set(after)
    if len(gone) != 1:
        sys.exit(f"Expected exactly one port to disappear, {len(gone)} did. Try again.")
    leader = gone.pop()
    remaining = set(after) & set(before)
    if len(remaining) != 1:
        sys.exit(
            f"Expected exactly one remaining port, found {len(remaining)}. Unplug other USB serial devices."
        )
    follower = remaining.pop()

    CONFIG.write_text(
        json.dumps({"leader": leader, "follower": follower}, indent=2) + "\n"
    )
    print(f"Leader:   {before[leader]} (serial {leader})")
    print(f"Follower: {before[follower]} (serial {follower})")
    print(f"Saved to {CONFIG.name}. Plug the leader back in.")


def resolve_ports() -> tuple[str, str]:
    """Return (follower, leader) device paths, looked up by saved USB serial number."""
    if not CONFIG.exists():
        print("No saved ports yet, running setup first.\n")
        setup()
        wait_for("Plug the leader back in")
    saved = json.loads(CONFIG.read_text())
    ports = usb_ports()
    missing = [name for name in ("follower", "leader") if saved[name] not in ports]
    if missing:
        sys.exit(
            f"Not connected: {', '.join(missing)}. Check cables or rerun `uv run main.py setup`."
        )
    return ports[saved["follower"]], ports[saved["leader"]]


def calibrate() -> None:
    follower, leader = resolve_ports()
    for args in (
        [
            "--robot.type=so100_follower",
            f"--robot.port={follower}",
            f"--robot.id={FOLLOWER_ID}",
        ],
        [
            "--teleop.type=so100_leader",
            f"--teleop.port={leader}",
            f"--teleop.id={LEADER_ID}",
        ],
    ):
        if code := subprocess.call([str(BIN / "lerobot-calibrate"), *args]):
            sys.exit(code)


def loop_args(command: str, argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=f"main.py {command}")
    parser.add_argument("--fps", type=int, default=60, help="control loop rate")
    parser.add_argument("--port", type=int, default=8000, help="dashboard port")
    parser.add_argument("--no-dashboard", action="store_true")
    parser.add_argument(
        "--no-viewer", action="store_true", help="skip the 3D view in the dashboard"
    )
    parser.add_argument("--log", type=Path, help="write every snapshot to this CSV")
    parser.add_argument(
        "--load-limit",
        type=float,
        default=95,
        help="hold each joint under this %% of its torque limit, 0 disables",
    )
    parser.add_argument(
        "--grip-limit",
        type=float,
        help="grip force: hold the gripper under this %% instead of --load-limit",
    )
    parser.add_argument(
        "--stall-time",
        type=float,
        default=0.25,
        help="seconds a joint may push over its limit without moving before it's held",
    )
    parser.add_argument(
        "--grip-overshoot",
        type=float,
        default=10,
        help="let the follower gripper close this %% of its range past calibration",
    )
    return parser.parse_args(argv)


def start_viewer(port: int) -> Viewer | None:
    """The 3D view, on the two ports after the dashboard's, or None if it can't start."""
    try:
        return Viewer(port + 1, port + 2)
    except OSError as error:
        print(f"3D view unavailable ({error}), the dashboard runs without it.")
        return None


def control_loop(
    bus: Bus,
    read: Callable[[], tuple[dict[str, float], dict[str, float]]],
    send: Callable[[dict[str, float]], dict[str, float]],
    args: argparse.Namespace,
) -> None:
    """Each cycle: `read` position and leader target, limit, `send` the goal.

    `send` returns the goal actually sent. Telemetry is published every cycle.
    Rate and limits come from `settings`, which the dashboard can change.
    """
    telemetry = Telemetry(bus)
    settings = LiveSettings(
        Settings(args.fps, args.load_limit, args.grip_limit, args.stall_time)
    )
    limiter = Limiter(0)
    log = args.log.open("w", newline="") if args.log else None
    writer = csv.writer(log) if log else None
    if writer:
        writer.writerow(log_header(list(bus.motors)))
        print(f"Logging to {args.log}")
    viewer = None if args.no_dashboard or args.no_viewer else start_viewer(args.port)
    dashboard = (
        None
        if args.no_dashboard
        else Dashboard(args.port, settings, viewer and viewer.url)
    )
    if dashboard:
        print(f"Dashboard: {dashboard.url}")
    print("Running, Ctrl+C to stop.")
    previous = time.perf_counter() - 1 / args.fps
    try:
        while True:
            start = time.perf_counter()
            dt, previous = start - previous, start
            current = settings.current
            limiter.max_usage = current.load_limit / 100
            limiter.per_joint = (
                {}
                if current.grip_limit is None
                else {GRIPPER: current.grip_limit / 100}
            )
            limiter.stall_time = current.stall_time
            position, target = read()
            goal = send(limiter.limit(position, target, telemetry.joints, dt))
            snapshot = telemetry.poll(position, target, goal, limiter.holds)
            snapshot["settings"] = current.to_dict()
            if dashboard:
                dashboard.publish(snapshot)
            if viewer:
                viewer.publish(snapshot)
            if writer:
                writer.writerow(log_row(snapshot))
            loads = " ".join(
                f"{j.get('load', 0):6.1f}" for j in snapshot["joints"].values()
            )
            print(f"\r{snapshot['hz']:5.1f} Hz  load %: {loads}", end="", flush=True)
            precise_sleep(1 / current.fps - (time.perf_counter() - start))
    except KeyboardInterrupt:
        print()
    finally:
        if dashboard:
            dashboard.close()
        if log:
            log.close()


def teleop(argv: list[str]) -> None:
    args = loop_args("teleop", argv)
    follower_port, leader_port = resolve_ports()
    robot = SO100Follower(SO100FollowerConfig(port=follower_port, id=FOLLOWER_ID))
    leader = SO100Leader(SO100LeaderConfig(port=leader_port, id=LEADER_ID))
    robot.connect()
    leader.connect()
    try:
        with overshoot(robot.bus, args.grip_overshoot / 100):
            control_loop(
                robot.bus,
                lambda: (robot.get_observation(), leader.get_action()),
                robot.send_action,
                args,
            )
    finally:
        leader.disconnect()
        robot.disconnect()


def demo(argv: list[str]) -> None:
    bus = DemoBus()
    control_loop(bus, bus.read, bus.send, loop_args("demo", argv))


def main() -> None:
    argv = sys.argv[1:]
    command = argv.pop(0) if argv and not argv[0].startswith("-") else "teleop"
    commands: dict[str, Callable[[list[str]], None]] = {
        "setup": lambda _: setup(),
        "calibrate": lambda _: calibrate(),
        "teleop": teleop,
        "demo": demo,
    }
    if command not in commands:
        sys.exit(__doc__)
    commands[command](argv)


if __name__ == "__main__":
    main()
