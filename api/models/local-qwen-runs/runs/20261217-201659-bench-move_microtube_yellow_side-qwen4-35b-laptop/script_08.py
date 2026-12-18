import pathlib, sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/see/rack-holes", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above", "/home/user/src/google/wetrobo-hub/api/move/top-down-reach"]
import grip_cap, rack_holes, tip_in_cameras as tic, top_down_reach as reach
from hub.motion import Arm
rack_holes.OUT = pathlib.Path(".")
arm = Arm("arm3", token="c12c478bb7e6693ef1b8ca80e6c49eba"); up = grip_cap._up(arm); across = lambda d: d - (d @ up) * up

HOLE_M = [0.1977, -0.188, 0.7857]  # site (0,4) open
arm.go_home(); arm.grip(0.0)
tip = float(arm.profile["tool"]["jaw_tip_link6_m"][2]); down = -up
print(grip_cap._to(arm, np.array(HOLE_M) + up * 0.035 - down * tip, pointing=down))