"""Read-only: every SO-101 servo's control registers, status and position (run with the API stopped)."""
import json, sys
sys.path.insert(0, ".")
import guarded_so101 as g
import bounded_servo_tuning as tuning
from control_policy import make_robot_config
robot = g.SOFollower(make_robot_config(port=g.PORT, id="my_awesome_follower_arm", use_degrees=True,
                                       disable_torque_on_disconnect=False, cameras={}))
bus = robot.bus
g.install_strict_reads(bus)
tuning.add_registers(bus)
bus.connect()
try:
    out = {}
    for reg in ("P_Coefficient", "D_Coefficient", "I_Coefficient", "Integral_Limit", "Goal_Velocity", "Acceleration",
                "Lock", "Phase", "Torque_Enable", "Status", "Present_Position", "Goal_Position", "Present_Load"):
        try:
            out[reg] = g.read_many(bus, reg)
        except Exception as exc:                        # noqa: BLE001
            out[reg] = f"read failed: {exc}"
    print(json.dumps(out, indent=1))
finally:
    bus.disconnect(disable_torque=False)
