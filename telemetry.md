# Servo telemetry

lerobot's SO-100 follower only reads `Present_Position`. The STS3215 servos also
report the registers below; `telemetry.py` reads them inside the teleop loop, because
only one process can own the serial port.

| Register | Snapshot key | Unit |
|---|---|---|
| `Present_Load` | `load` | % of max torque, sign is direction. Read every cycle. |
| `Present_Current` | `current` | mA (6.5 mA per step) |
| `Present_Temperature` | `temperature` | °C |
| `Present_Voltage` | `voltage` | V |
| `Present_Velocity` | `velocity` | encoder steps/s |
| `Status` | `status`, `alarms` | bits: 0 voltage, 1 encoder, 2 temperature, 3 current, 5 overload |
| `Torque_Limit`, `Max_Torque_Limit` | `torque_limit`, `max_torque_limit` | % of max torque, read once |
| `Protection_Current` | `protection_current` | mA, read once |
| `Overload_Torque` | `overload_torque` | % torque the servo drops to when overloaded |
| `Max_Temperature_Limit` | `max_temperature` | °C, read once |

Each joint also carries `position`, `target` (the leader), `goal` (sent after the
[load limiter](limiter.md)) and `limited`.

The slow registers are read one per cycle in rotation, so each refreshes every 5
cycles. A failed telemetry read is counted in `errors` and never stops teleop.

lerobot lowers the gripper's `Max_Torque_Limit` to 50%, so its load is best judged
relative to the lower of `torque_limit` and `max_torque_limit`, which is what
the dashboard does.
