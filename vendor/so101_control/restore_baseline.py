"""Write the API's resume baseline back on the motors that differ (run with the API stopped).
partnerlab 2026-11-07: a back-out job ended on a telemetry error before the API restored the gains it
raises for moving joints (P 32, Goal_Velocity 100, Acceleration 2 on pan/shoulder/elbow)."""
import json, sys, time
sys.path.insert(0, ".")
import guarded_so101 as g
import bounded_servo_tuning as tuning
from control_policy import make_robot_config
BASELINE = {"P_Coefficient": 16, "D_Coefficient": 32, "I_Coefficient": 0, "Integral_Limit": 0,
            "Goal_Velocity": 0, "Acceleration": 0}
robot = g.SOFollower(make_robot_config(port=g.PORT, id="my_awesome_follower_arm", use_degrees=True,
                                       disable_torque_on_disconnect=False, cameras={}))
bus = robot.bus
g.install_strict_reads(bus)
tuning.add_registers(bus)
bus.connect()
report = {"unix_s": time.time(), "written": {}}
try:
    if any(v != 0 for v in g.read_many(bus, "Status").values()):
        raise RuntimeError("a servo reports a fault; not writing")
    for reg, want in BASELINE.items():
        for name, v in g.read_many(bus, reg).items():
            if v != want:
                bus.write(reg, name, want, normalize=False)
                report["written"].setdefault(reg, {})[name] = [v, want]
    after = {reg: g.read_many(bus, reg) for reg in BASELINE}
    bad = {reg: {n: v for n, v in vals.items() if v != BASELINE[reg]} for reg, vals in after.items()}
    bad = {k: v for k, v in bad.items() if v}
    report["readback_mismatch"] = bad
    report["torque"] = g.read_many(bus, "Torque_Enable")
finally:
    bus.disconnect(disable_torque=False)
(g.ROOT / f"baseline-restore-{time.time_ns()}.json").write_text(json.dumps(report, indent=1))
print(json.dumps(report, indent=1))
