import pathlib, sys, time, numpy as np
sys.path[:0] = ["/home/user/src/google/wetrobo-hub", "/home/user/src/google/wetrobo-hub/api/see/tip-in-cameras", "/home/user/src/google/wetrobo-hub/api/see/rack-holes", "/home/user/src/google/wetrobo-hub/api/cap/grip-cap-from-above", "/home/user/src/google/wetrobo-hub/api/move/top-down-reach"]
import grip_cap, rack_holes, tip_in_cameras as tic, top_down_reach as reach
from hub.motion import Arm
rack_holes.OUT = pathlib.Path(".")
arm = Arm("arm3", token="c12c478bb7e6693ef1b8ca80e6c49eba"); up = grip_cap._up(arm); across = lambda d: d - (d @ up) * up
TUBE = "the clear microtube with a white cap standing upright in the yellow rack, nearest the far end of the rack"

arm.go_home()
g = rack_holes.grid(5, 16, "arm3", "yellow_microtube_rack", cameras=["side"])
if not g.get("ok"): raise SystemExit("no grid: " + str(g.get("why")))
deck = g["deck_height_mm"] / 1000
tube = tic.point_on_plane_by_eye("arm3", "the top rim of " + TUBE, "side", deck + 0.015, save_to=".")
p = np.array(tube["point_m"]); site = min(g["sites"], key=lambda s: np.linalg.norm(across(p - np.array(s["centre_m"]))))
TOP = np.array(site["centre_m"]) + up * 0.015
off = float(np.linalg.norm(across(p - np.array(site["centre_m"])))) * 1000
print("VERDICT:", "ok - snapped to grid hole" if off <= 8 else f"FAR ({off:.1f} mm from nearest hole) - re-describe TUBE")
print({k: tube.get(k) for k in ("ok", "picture", "why")}, "tube row", site["row"], "col", site["col"], "off_mm", round(off, 1), "TOP", TOP.round(4).tolist())
for s in g["sites"]:
    if 2 <= abs(s["row"] - site["row"]) + abs(s["col"] - site["col"]) <= 4 and (s["row"] == site["row"] or s["col"] == site["col"]) and reach.where("arm3", (np.array(s["centre_m"]) + up * 0.02).tolist())["inside"]:
        print("hole", s["row"], s["col"], "o" if s["open"] else ".", [round(v, 4) for v in s["centre_m"]])