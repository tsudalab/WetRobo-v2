import sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above"]
import grip_cap, tip_in_cameras as tic
from hub.motion import Arm
from hub.calibrate_tip import TableFrame
arm = Arm("arm3", token="b2d716f87dee60942bf1772282342e16")
CAP = [0.47861, 0.18623, 0.53045]
arm.go_home(); arm.grip(0.65)
up = grip_cap._up(arm); top = np.array(CAP)
lean = grip_cap.lean_that_reaches("arm3", [top + up * 0.06, top + up * (grip_cap.HOVER_M + grip_cap.HEADROOM_M), top - up * grip_cap.DEPTH_M])
axis = grip_cap.pointing(arm, top, lean or 0.0)
tip = float(arm.profile["tool"]["jaw_tip_link6_m"][2])
over = grip_cap._to(arm, top + up * 0.06 - axis * tip, pointing=axis)
print("lean", lean, "over residual_mm", over.get("residual_mm"), "ee", np.round(arm.ee(), 4).tolist())