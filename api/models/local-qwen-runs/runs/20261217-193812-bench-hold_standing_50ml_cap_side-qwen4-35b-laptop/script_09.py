import sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above"]
import grip_cap, tip_in_cameras as tic
from hub.motion import Arm
from hub.calibrate_tip import TableFrame
arm = Arm("arm3", token="b2d716f87dee60942bf1772282342e16")
up = grip_cap._up(arm)
start = arm.ee()
arm.move_path([(start + up * 0.035).tolist()], duration_s=3.0, preserve_rotation=True)
print("rose_mm", round(float((arm.ee() - start) @ up) * 1000, 1), "gripper", round(arm.gripper(), 3))
time.sleep(2.0)
arm.move_path([start.tolist()], duration_s=3.0, preserve_rotation=True)
print("returned_mm", round(float(np.linalg.norm(arm.ee() - start)) * 1000, 1))
print(grip_cap.release(arm, up_m=0.04))