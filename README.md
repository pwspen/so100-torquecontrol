# robot

Teleoperate an SO-100 follower arm from an SO-100 leader arm with [LeRobot](https://github.com/huggingface/lerobot).

```bash
uv run main.py setup      # once: unplug the leader when asked, ports are saved to ports.json
uv run main.py calibrate  # once per arm
uv run main.py            # teleoperate (Ctrl+C to stop)
```

Arms are identified by USB serial number, so replugging or swapping ports is fine.
`ports.json` is machine-specific and not committed. Extra arguments after `teleop`
are passed to `lerobot-teleoperate`.
