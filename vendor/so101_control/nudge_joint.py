"""Move one joint a few encoder ticks while holding (API stopped): used when a joint rests
exactly on its calibrated limit and the API refuses to resume (partnerlab 2026-11-04).
    sg dialout -c "~/miniforge3/envs/lerobot/bin/python nudge_joint.py shoulder_lift 1310"
"""
import sys, time
import guarded_so101 as g
import bounded_servo_tuning as tuning
from control_policy import make_robot_config
name, goal = sys.argv[1], int(sys.argv[2])
robot = g.SOFollower(make_robot_config(port=g.PORT, id="my_awesome_follower_arm", use_degrees=True,
                                       disable_torque_on_disconnect=False, cameras={}))
bus = robot.bus; g.install_strict_reads(bus); tuning.add_registers(bus); bus.connect()
try:
    pres = bus.read("Present_Position", name, normalize=False)
    assert abs(goal - pres) <= 60, f"refusing a jump of {goal - pres} ticks"
    if any(v != 1 for v in g.read_many(bus, "Torque_Enable").values()):
        g.prime_and_enable(bus, g.read_many(bus, "Present_Position"))      # hold where it is first
        print("holding enabled at the present position")
    bus.write("Goal_Position", name, goal, normalize=False)
    time.sleep(1.5)
    print(name, "present", pres, "->", bus.read("Present_Position", name, normalize=False), "goal", goal)
finally:
    bus.disconnect(disable_torque=False)
