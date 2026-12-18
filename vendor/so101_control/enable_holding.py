"""Enable holding torque at the arm's present position (partnerlab, 2026-11-04).

After lerobot-calibrate the motors are torque-off and the API refuses to move or resume
("Resume requires calibrated, already enabled holding joints"); the API never enables a
motor itself. This does what labb's procedure requires: write the present position as
the hold goal first, then enable torque (guarded_so101.prime_and_enable), so nothing
jumps. Run with the API stopped (it owns the serial bus):
    sg dialout -c "~/miniforge3/envs/lerobot/bin/python enable_holding.py"
"""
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
    raw = g.read_many(bus, "Present_Position")
    print("present:", raw)
    g.prime_and_enable(bus, raw)
    print("torque:", g.read_many(bus, "Torque_Enable"), "goal:", g.read_many(bus, "Goal_Position"))
finally:
    bus.disconnect(disable_torque=False)
print("holding at the present position; torque stays enabled")
