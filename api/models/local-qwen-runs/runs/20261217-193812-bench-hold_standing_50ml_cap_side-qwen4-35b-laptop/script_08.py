import sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above"]
import grip_cap, tip_in_cameras as tic
from hub.motion import Arm
from hub.calibrate_tip import TableFrame
arm = Arm("arm3", token="b2d716f87dee60942bf1772282342e16")
CAP = [0.39992, 0.18935, 0.52727]
top = np.array(CAP)
got = grip_cap.grip_camera_height(arm, top, 34, depth_m=0.014)
print({k: got.get(k) for k in ("ok", "holding_something", "closed_mm")}, "approach residual_mm", got["approach"].get("residual_mm"))