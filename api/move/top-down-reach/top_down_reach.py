"""Where on its table an arm can come down on something from above — before trying.

A Piper pointing its gripper straight down has to keep its wrist high above the fingertips, and its
wrist bends only so far, so the higher the thing to be gripped stands, the narrower the ring around the
arm's base in which the fingertips reach it: with the stock gripper, at the table 8-48 cm from the base
axis, at 9 cm 12-37 cm, at 12 cm only 22-28 cm, at 15 cm nowhere (firstbench, 2026-12-05). On that day both
tables' cap-opening attempts failed with the tube standing outside that ring; nothing had said so.

    ring(arm, tip_height_m, lean_deg=0)     the ring for fingertips at that height above the table
    where(arm, point_m, lean_deg=0)         is this point (robot frame) inside it; how far to move the thing
    hold_point(turner, tube_top_m, holder=) out of reach: where the holding arm, having lifted the tube out
                                            of its rack, holds it so that the turner comes down on its cap
    draw(arm, cameras, tip_height_m, ...)   the ring drawn on the cameras' pictures, for placing things

These are the planner's own answers (hub.pointing.solve_position_axis, the gripper within 2 degrees of
the wanted direction and 1.5 mm of the point), tabulated once per arm geometry by build(); nothing here
moves the arm, and an answer of "outside" refuses nothing: it says where the thing would have to stand.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
TABLE_FILE = HERE / "reach_table.json"
DEFAULT_TABLE_UP_M = 0.3895        # firstbench's tables along the arm's vertical (see/rack-holes: closed fingertips touch them here)
HEIGHTS_M = [round(0.01 * i, 2) for i in range(0, 23)]
LEANS_DEG = [0, 5, 10, 15, 20, 30]
RADII_M = [round(0.06 + 0.01 * i, 2) for i in range(0, 62)]


def _hub():
    root = next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root


def _profile(arm_name: str) -> dict:
    _hub()
    from hub import registry
    return {a["name"]: a for a in registry.arms()}[arm_name]


def geometry_key(profile: dict, ranges) -> str:
    """Arms with the same finger length and the same first five joint ranges share one table."""
    tip = round(float(profile["tool"]["jaw_tip_link6_m"][2]), 4)
    text = json.dumps([tip, np.round(np.asarray(ranges, float)[:5], 3).tolist()])
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def frame(arm_name: str, arm=None) -> dict:
    """The arm's vertical, its table's height, and where its base axis (joint 1) meets the table."""
    profile = _profile(arm_name) if arm is None else arm.profile
    block = profile.get("frame") or {}
    up = np.asarray(block.get("vertical_m", [0.0, 0.0, 1.0]), float)
    up /= np.linalg.norm(up)
    table_up = float(block.get("table_up_m", DEFAULT_TABLE_UP_M))
    table = load_table()
    entry = table["arms"].get(arm_name)
    if entry is None:
        raise KeyError(f"no reach table for {arm_name} yet: run build('{arm_name}') once (model only, a few minutes)")
    axis = np.asarray(entry["axis_point_m"], float)
    axis = axis - up * (axis @ up - table_up)
    forward = np.asarray(entry["forward"], float)
    return {"up": up, "table_up_m": table_up, "axis_on_table_m": axis, "forward": forward,
            "geometry": entry["geometry"], "joint1_range_rad": entry["joint1_range_rad"]}


def load_table() -> dict:
    if not TABLE_FILE.is_file():
        return {"arms": {}, "geometries": {}}
    return json.loads(TABLE_FILE.read_text())


def _band(rows: dict, height_m: float, lean_deg: float) -> tuple[float, float] | None:
    """The radii that work at a height and a lean: between tabulated heights the narrower neighbour's
    (a ring that exists at 9 cm and at 12 cm exists in between, at least as wide as the narrower)."""
    lean = min(LEANS_DEG, key=lambda v: abs(v - lean_deg))
    below = max((h for h in HEIGHTS_M if h <= height_m + 1e-9), default=HEIGHTS_M[0])
    above = min((h for h in HEIGHTS_M if h >= height_m - 1e-9), default=None)
    bands = []
    for h in {below, above}:
        if h is None:
            return None                      # higher than anything tabulated
        band = rows.get(f"{lean}/{h:.2f}")
        if band is None:
            return None
        bands.append(band)
    return max(b[0] for b in bands), min(b[1] for b in bands)


def ring(arm_name: str, tip_height_m: float, lean_deg: float = 0.0) -> dict:
    """The ring around the arm's base axis in which fingertips at this height above the table are reached.

    lean_deg leans the gripper outward from straight down (its fingertips farther from the base than its
    wrist): 10 degrees widens the ring a great deal, but a cap turned by a leaning wrist is turned about
    the wrong axis, so lean for picking and pushing, not for unscrewing.
    """
    f = frame(arm_name)
    rows = load_table()["geometries"][f["geometry"]]["bands"]
    band = _band(rows, float(tip_height_m), float(lean_deg))
    out = {"arm": arm_name, "tip_height_m": round(float(tip_height_m), 4), "lean_deg": float(lean_deg),
           "axis_on_table_m": [round(float(v), 4) for v in f["axis_on_table_m"]],
           "forward": [round(float(v), 4) for v in f["forward"]],
           "joint1_range_rad": f["joint1_range_rad"], "motion_commanded": False}
    if band is None or band[0] > band[1]:
        return {**out, "reachable": False,
                "note": "no radius works at this height with this lean: lower the thing, or lean the gripper"}
    return {**out, "reachable": True, "r_min_m": round(band[0], 3), "r_max_m": round(band[1], 3)}


def where(arm_name: str, point_m, lean_deg: float = 0.0) -> dict:
    """Is this point (robot frame, where the fingertips should be) inside the ring, and if not, how far
    the thing has to move toward or away from the arm's base. An answer, not a refusal."""
    f = frame(arm_name)
    p = np.asarray(point_m, float)
    height = float(p @ f["up"] - f["table_up_m"])
    flat = p - f["up"] * (p @ f["up"] - f["table_up_m"]) - f["axis_on_table_m"]
    radius = float(np.linalg.norm(flat))
    angle = float(np.degrees(np.arctan2(flat @ np.cross(f["up"], f["forward"]), flat @ f["forward"])))
    out = {**ring(arm_name, height, lean_deg), "radius_m": round(radius, 3), "height_above_table_m": round(height, 4),
           "angle_from_forward_deg": round(angle, 1)}
    lo, hi = f["joint1_range_rad"]
    out["within_joint1"] = bool(np.radians(angle) >= lo and np.radians(angle) <= hi)
    leans = [l for l in LEANS_DEG if (r := ring(arm_name, height, l)).get("reachable") and r["r_min_m"] <= radius <= r["r_max_m"]]
    out["smallest_lean_that_reaches_deg"] = min(leans) if leans else None
    if not out.get("reachable"):
        out["inside"] = False
        return out
    out["inside"] = bool(out["r_min_m"] <= radius <= out["r_max_m"] and out["within_joint1"])
    if not out["inside"]:
        out["when_outside"] = ("the holding arm lifts the thing out of its rack and holds it inside the ring: "
                               "hold_point(turner, tube_top_m, holder=...) says where")
    if radius > out["r_max_m"]:
        out["move_m"] = round(radius - out["r_max_m"], 3)
        out["move"] = f"{out['move_m'] * 100:.0f} cm nearer the arm's base, at least"
    elif radius < out["r_min_m"]:
        out["move_m"] = round(out["r_min_m"] - radius, 3)
        out["move"] = f"{out['move_m'] * 100:.0f} cm farther from the arm's base, at least"
    return out


def arm_to_arm(from_arm: str, to_arm: str) -> dict:
    """The 4x4 transform from one arm's robot frame into another's, through a camera calibrated for both
    (accepted transforms only). None when no camera has both: then place the other arm from the pictures."""
    _hub()
    from hub import vision
    for path in sorted(vision.CALIBRATION.glob("*.json")):
        camera = path.name.split(".")[0]
        try:
            have = vision.calibrated_arms(camera)
            if from_arm not in have or to_arm not in have:
                continue
            a, b = (json.loads(have[n].read_text()) for n in (from_arm, to_arm))
        except (OSError, ValueError):
            continue
        if a.get("accepted") and b.get("accepted"):
            transform = np.asarray(b["T_robot_camera"], float) @ np.linalg.inv(np.asarray(a["T_robot_camera"], float))
            return {"transform": transform, "through_camera": camera}
    return {"transform": None, "through_camera": None}


def hold_point(turner: str, tube_top_m, *, holder: str | None = None, tube_length_m: float = 0.115,
               grip_depth_m: float = 0.02, clear_m: float = 0.01, rack_top_m: float = 0.06,
               margin_m: float = 0.03) -> dict:
    """Where to hold a tube that the turner cannot come down on where it stands.

    Out of reach, the ordinary way is that the holding arm takes the tube out of its rack (operator,
    2026-12-05: "届かない時は普通に、支える腕がチューブをラックから抜くのが常識"), not a person moving the
    rack: it grips the body from the side above the rack, lifts it straight up until its bottom clears the
    rack, carries it into the turner's ring and holds it upright, its bottom just above the table (as low
    as it can, because the ring narrows with height). The turner then grips the cap from straight above.

    tube_top_m is the cap's top where the tube stands now, in the turner's robot frame. The answer has the
    points in the turner's frame, and in the holder's when a camera is calibrated for both arms. The
    default sizes are a 50 mL tube (115 mm with its cap) in the blue rack (top 6 cm above the table).
    """
    f = frame(turner)
    up, side = f["up"], np.cross(f["up"], f["forward"])
    top = np.asarray(tube_top_m, float)
    now_height = float(top @ up - f["table_up_m"])
    flat = top - up * (top @ up - f["table_up_m"]) - f["axis_on_table_m"]
    radius = float(np.linalg.norm(flat))
    angle = float(np.arctan2(flat @ side, flat @ f["forward"]))
    held_top = tube_length_m + clear_m
    tips = held_top - grip_depth_m
    band = ring(turner, tips)
    out = {"turner": turner, "holder": holder, "motion_commanded": False,
           "now": where(turner, top - up * grip_depth_m),
           "lift_m": round(max(0.0, rack_top_m + clear_m - (now_height - tube_length_m)), 3),
           "held_cap_top_above_table_m": round(held_top, 3), "turner_fingertips_above_table_m": round(tips, 3)}
    if not band.get("reachable"):
        return {**out, "reachable": False,
                "note": f"held {clear_m * 100:.0f} cm above the table the cap is too high for any radius; "
                        "hold it lower (over the table's edge) or shorter"}
    lo, hi = band["r_min_m"] + margin_m, band["r_max_m"] - margin_m
    target_r = float(np.clip(radius, lo, hi)) if lo <= hi else (band["r_min_m"] + band["r_max_m"]) / 2
    j_lo, j_hi = f["joint1_range_rad"]
    target_a = float(np.clip(angle, j_lo + 0.1, j_hi - 0.1))
    held = f["axis_on_table_m"] + target_r * (np.cos(target_a) * f["forward"] + np.sin(target_a) * side) + up * held_top
    out.update({"reachable": True, "ring_m": [band["r_min_m"], band["r_max_m"]],
                "radius_now_m": round(radius, 3), "radius_held_m": round(target_r, 3),
                "carry_m": round(float(np.linalg.norm((held - top) - up * ((held - top) @ up))), 3),
                "held_cap_top_m": [round(float(v), 4) for v in held],
                "turner_grip_point_m": [round(float(v), 4) for v in held - up * grip_depth_m],
                "already_inside": bool(out["now"].get("inside"))})
    if holder:
        link = arm_to_arm(turner, holder)
        if link["transform"] is None:
            out["holder_frame"] = None
            out["holder_note"] = (f"no camera is calibrated for both {turner} and {holder}: place {holder} from the "
                                  f"pictures, relative to {turner}")
        else:
            t = link["transform"]
            out["holder_frame"] = {"through_camera": link["through_camera"],
                                   "cap_top_now_m": [round(float(v), 4) for v in t[:3, :3] @ top + t[:3, 3]],
                                   "held_cap_top_m": [round(float(v), 4) for v in t[:3, :3] @ held + t[:3, 3]]}
    return out


def draw(arm_name: str, cameras: list[str], tip_height_m: float, output: str, lean_deg: float = 0.0) -> dict:
    """The ring drawn on each camera's picture (on the table: where the thing must stand), saved under output."""
    _hub()
    from PIL import Image, ImageDraw
    from hub import vision
    answer = ring(arm_name, tip_height_m, lean_deg)
    f = frame(arm_name)
    side = np.cross(f["up"], f["forward"])
    lo, hi = f["joint1_range_rad"]
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    pictures = {}
    for camera in cameras:
        shot = vision.snapshot(camera)
        record = json.loads(vision.calibration_path(camera, arm_name).read_text())
        to_camera = np.linalg.inv(np.asarray(record["T_robot_camera"], float))
        image = Image.fromarray(shot.rgb).convert("RGB")
        pen = ImageDraw.Draw(image, "RGBA")

        def pixel(point):
            c = to_camera[:3, :3] @ point + to_camera[:3, 3]
            if c[2] <= 0.05:
                return None
            return shot.fx * c[0] / c[2] + shot.cx, shot.fy * c[1] / c[2] + shot.cy

        if answer.get("reachable"):
            for radius in np.arange(answer["r_min_m"], answer["r_max_m"] + 1e-6, 0.01):
                for angle in np.arange(lo, hi, 0.03 / max(radius, 0.05)):
                    uv = pixel(f["axis_on_table_m"] + radius * (np.cos(angle) * f["forward"] + np.sin(angle) * side))
                    if uv and 0 <= uv[0] < image.width and 0 <= uv[1] < image.height:
                        pen.ellipse([uv[0] - 2, uv[1] - 2, uv[0] + 2, uv[1] + 2], fill=(0, 200, 0, 110))
        base = pixel(f["axis_on_table_m"])
        if base:
            pen.ellipse([base[0] - 5, base[1] - 5, base[0] + 5, base[1] + 5], fill=(255, 0, 255, 255))
        path = out / f"{arm_name}-{camera}-reach-{int(round(tip_height_m * 1000))}mm.png"
        image.save(path)
        pictures[camera] = str(path)
    return {**answer, "pictures": pictures,
            "legend": "green: where a thing may stand for fingertips at this height to reach it from above; magenta: the arm's base axis"}


def build(arm_name: str, leans=None, heights=None) -> dict:
    """Tabulate the ring for this arm's geometry with the planner (model only; about 0.3 s per point).

    An arm whose finger length and first five joint ranges match a geometry already tabulated only has
    its base axis recorded (seconds): firstbench's four Pipers share one table.
    """
    _hub()
    from hub.motion import Arm
    from hub.pointing import solve_position_axis
    arm = Arm(arm_name)
    up = np.asarray((arm.profile.get("frame") or {}).get("vertical_m", [0, 0, 1]), float)
    up /= np.linalg.norm(up)
    home = np.asarray(arm.profile["home_q_rad"], float)
    home[5] = float(arm.q()[5])              # the wrist's roll is not part of this; keep the measured one
    ranges = np.asarray(arm.joint_ranges(), float)
    # The base axis: the flange, with only joint 1 turning, runs on a circle about it.
    circle = []
    for turn in np.linspace(-1.5, 1.5, 7):
        q = home.copy()
        q[0] = turn
        circle.append(arm.fk(q))
    circle = np.asarray(circle)
    centre0 = circle.mean(0)
    _, _, vt = np.linalg.svd(circle - centre0)
    xy = np.c_[(circle - centre0) @ vt[0], (circle - centre0) @ vt[1]]
    solved = np.linalg.lstsq(np.c_[2 * xy, np.ones(len(xy))], (xy ** 2).sum(1), rcond=None)[0]
    axis_point = centre0 + solved[0] * vt[0] + solved[1] * vt[1]
    forward = arm.fk(home) - axis_point
    forward -= up * (forward @ up)
    forward /= np.linalg.norm(forward)
    tip = float(arm.profile["tool"]["jaw_tip_link6_m"][2])
    key = geometry_key(arm.profile, ranges)
    table = load_table()
    table["arms"][arm_name] = {"geometry": key, "axis_point_m": [round(float(v), 5) for v in axis_point],
                               "forward": [round(float(v), 5) for v in forward],
                               "joint1_range_rad": [round(float(v), 3) for v in ranges[0]]}
    bands = table["geometries"].setdefault(key, {"tip_m": tip, "bands": {}})["bands"]
    seeds = (home, np.array([0.0, 1.0, -1.0, 0.0, 0.5, home[5]]))
    for lean in (LEANS_DEG if leans is None else leans):
        direction = -up * np.cos(np.radians(lean)) + forward * np.sin(np.radians(lean))
        for height in (HEIGHTS_M if heights is None else heights):
            name = f"{lean}/{height:.2f}"
            if name in bands:
                continue
            good = []
            for radius in RADII_M:
                point = axis_point - up * (axis_point @ up - DEFAULT_TABLE_UP_M) + forward * radius + up * height
                if any(solve_position_axis(arm, seed, point - direction * tip, direction)["valid"] for seed in seeds):
                    good.append(radius)
            bands[name] = [min(good), max(good)] if good else None
            print(name, bands[name], flush=True)
    return table


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("--arm", required=True); b.add_argument("--lean", type=int, action="append")
    b.add_argument("--part", help="write this part file instead of the table (for running leans side by side)")
    r = sub.add_parser("ring"); r.add_argument("--arm", required=True); r.add_argument("--tip-height-mm", type=float, required=True)
    r.add_argument("--lean-deg", type=float, default=0.0)
    d = sub.add_parser("draw"); d.add_argument("--arm", required=True); d.add_argument("--camera", action="append", required=True)
    d.add_argument("--tip-height-mm", type=float, required=True); d.add_argument("--lean-deg", type=float, default=0.0)
    d.add_argument("--output", required=True)
    h = sub.add_parser("hold"); h.add_argument("--turner", required=True); h.add_argument("--holder")
    h.add_argument("--cap-top", type=float, nargs=3, required=True, help="the cap's top now, turner's frame (m)")
    args = parser.parse_args()
    if args.cmd == "build":
        result = build(args.arm, leans=args.lean)
        Path(args.part or TABLE_FILE).write_text(json.dumps(result, indent=1) + "\n")
    elif args.cmd == "hold":
        print(json.dumps(hold_point(args.turner, args.cap_top, holder=args.holder), indent=1))
    elif args.cmd == "ring":
        print(json.dumps(ring(args.arm, args.tip_height_mm / 1000, args.lean_deg), indent=1))
    else:
        print(json.dumps(draw(args.arm, args.camera, args.tip_height_mm / 1000, args.output, args.lean_deg), indent=1))
