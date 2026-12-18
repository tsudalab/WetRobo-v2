import pathlib, sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/see/rack-holes", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above", "/home/user/src/google/wetrobo-hub/api/move/top-down-reach"]
import grip_cap, rack_holes, tip_in_cameras as tic, top_down_reach as reach
from hub.motion import Arm
rack_holes.OUT = pathlib.Path(".")
arm = Arm("arm3", token="c12c478bb7e6693ef1b8ca80e6c49eba"); up = grip_cap._up(arm); across = lambda d: d - (d @ up) * up

arm.go_home()
g = rack_holes.grid(5, 16, "arm3", "yellow_microtube_rack", cameras=["side"])
if not g.get("ok"): raise SystemExit("no grid: " + str(g.get("why")))
deck = g["deck_height_mm"] / 1000
print("deck_mm", g["deck_height_mm"], "pitch", g["pitch_mm"])
# Print all sites with row/col/open/centre
for s in g["sites"]:
    print("site", s["row"], s["col"], "open" if s["open"] else "OCC", [round(v,4) for v in s["centre_m"]])