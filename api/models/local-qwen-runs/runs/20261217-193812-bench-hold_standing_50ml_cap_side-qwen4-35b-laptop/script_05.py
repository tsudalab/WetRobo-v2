import sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above"]
import grip_cap, tip_in_cameras as tic
from hub.motion import Arm
from hub.calibrate_tip import TableFrame
arm = Arm("arm3", token="b2d716f87dee60942bf1772282342e16")
print(grip_cap.release(arm))