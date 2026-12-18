"""Re-measure the SO-101's joint ranges by hand, keeping its homing (partnerlab, 2026-11-07).

The 11-04 calibration recorded shoulder_lift over only ~67 degrees, so the API refused the
home pose recorded by hand that day. A new lerobot-calibrate would also move every joint's
zero (homing) and invalidate the stored rest/home poses; this keeps the homing offsets and
only widens each joint's recorded range to what a person sweeps now (never narrows it).

Run with the API stopped (it owns the bus), as: sg dialout -c "python record_ranges.py".
All motors go limp at start: a person holds the arm and moves each joint (not wrist_roll)
end to end. Touch ~/.local/state/so101-control/range_done to finish; live min/pos/max are in
range_live.json. At the end the motors hold wherever the arm is (present position first).
"""
import json
import shutil
import time
from pathlib import Path

import guarded_so101 as g
import bounded_servo_tuning as tuning
from control_policy import make_robot_config
from lerobot.motors.motors_bus import MotorCalibration

STATE = Path.home() / ".local/state/so101-control"
FLAG, LIVE = STATE / "range_done", STATE / "range_live.json"
robot = g.SOFollower(make_robot_config(port=g.PORT, id="my_awesome_follower_arm", use_degrees=True,
                                       disable_torque_on_disconnect=False, cameras={}))
old = dict(robot.calibration)
backup = robot.calibration_fpath.with_name(robot.calibration_fpath.stem + ".before-ranges-20261107.json")
if not backup.exists():
    shutil.copy2(robot.calibration_fpath, backup)
bus = robot.bus
g.install_strict_reads(bus)
tuning.add_registers(bus)
bus.connect()
motors = [m for m in bus.motors if m != "wrist_roll"]
FLAG.unlink(missing_ok=True)
start = bus.sync_read("Present_Position", motors, normalize=False)
mins, maxes = dict(start), dict(start)
report = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "kept_homing": True}
try:
    bus.disable_torque()
    print("torque off: hold the arm and sweep each joint end to end", flush=True)
    t0 = time.time()
    while not FLAG.exists() and time.time() - t0 < 900:
        pos = bus.sync_read("Present_Position", motors, normalize=False)
        for m in motors:
            mins[m], maxes[m] = min(mins[m], pos[m]), max(maxes[m], pos[m])
        LIVE.write_text(json.dumps({m: {"min": mins[m], "pos": pos[m], "max": maxes[m],
                                        "recorded_min": old[m].range_min, "recorded_max": old[m].range_max}
                                    for m in motors}))
        time.sleep(0.05)
    report["finished_by"] = "flag" if FLAG.exists() else "15 min timeout"
    new = {}
    for name, c in old.items():
        lo, hi = (min(c.range_min, mins[name]), max(c.range_max, maxes[name])) if name in motors \
            else (c.range_min, c.range_max)
        new[name] = MotorCalibration(id=c.id, drive_mode=c.drive_mode, homing_offset=c.homing_offset,
                                     range_min=int(lo), range_max=int(hi))
    bus.write_calibration(new)
    robot.calibration = new
    robot._save_calibration()
    report["ranges"] = {n: {"before": [old[n].range_min, old[n].range_max], "after": [new[n].range_min, new[n].range_max]}
                        for n in old}
finally:
    raw = g.read_many(bus, "Present_Position")
    g.prime_and_enable(bus, raw)
    bus.disconnect(disable_torque=False)
    report["holding_at"] = raw
    (STATE / f"range-recording-{time.time_ns()}.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report), flush=True)
