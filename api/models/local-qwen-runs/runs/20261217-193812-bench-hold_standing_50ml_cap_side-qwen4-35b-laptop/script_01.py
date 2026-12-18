import sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above"]
import grip_cap, tip_in_cameras as tic
from hub.motion import Arm
from hub.calibrate_tip import TableFrame
arm = Arm("arm3", token="b2d716f87dee60942bf1772282342e16"); tf = TableFrame(arm)
arm.go_home()
cap = tic.point_on_plane_by_eye("arm3", "the top centre of the blue screw cap of the standalone empty 50 mL tube standing directly on the table next to the green rack (not the tube inside the blue rack)", "side", 0.115, save_to=".")
print({k: cap.get(k) for k in ("ok", "point_m", "table_m", "grazing_deg", "picture", "why")})