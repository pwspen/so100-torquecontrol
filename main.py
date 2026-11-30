"""Teleoperate an SO-100 follower arm from an SO-100 leader arm.

Usage:
    uv run main.py setup      # detect which USB port is leader / follower
    uv run main.py calibrate  # calibrate both arms (once)
    uv run main.py            # teleoperate
"""

import json
import subprocess
import sys
import time
from pathlib import Path

from serial.tools import list_ports

CONFIG = Path(__file__).with_name("ports.json")
BIN = Path(sys.executable).parent
FOLLOWER_ID = "follower"
LEADER_ID = "leader"


def usb_ports() -> dict[str, str]:
    """Map USB serial number -> device path for every USB serial port."""
    return {p.serial_number: p.device for p in list_ports.comports() if p.serial_number}


def wait_for(prompt: str) -> None:
    input(f"{prompt} then press Enter... ")
    time.sleep(0.5)


def setup() -> None:
    wait_for("Plug in BOTH arms")
    before = usb_ports()
    if len(before) < 2:
        sys.exit(
            f"Expected 2 USB serial ports, found {len(before)}: {list(before.values())}"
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


def run(cmd: str, *args: str) -> None:
    sys.exit(subprocess.call([str(BIN / cmd), *args]))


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


def teleop() -> None:
    follower, leader = resolve_ports()
    run(
        "lerobot-teleoperate",
        "--robot.type=so100_follower",
        f"--robot.port={follower}",
        f"--robot.id={FOLLOWER_ID}",
        "--teleop.type=so100_leader",
        f"--teleop.port={leader}",
        f"--teleop.id={LEADER_ID}",
        *sys.argv[2:],
    )


def main() -> None:
    command = sys.argv[1] if len(sys.argv) > 1 else "teleop"
    commands = {"setup": setup, "calibrate": calibrate, "teleop": teleop}
    if command not in commands:
        sys.exit(__doc__)
    commands[command]()


if __name__ == "__main__":
    main()
