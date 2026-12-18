"""Put a task's object back where a run is to find it, between bench runs.

A carry task moves its object to the target, so the next run would start with it already there. This measures
the object and carries it back to the start spot of the task's place file (`start_table_xy`), with the same unit
the task uses. It is the bench's own upkeep, not part of any run: nothing it does is recorded as a run's doing.

    python3 benchmark/reset_place.py --task move_lying_tube_to_target_eye [--dry-run]

Two things it is careful about, both measured on 2026-12-12:

- **Where only one camera can see it.** `ends_by_eye` needs two; the left table's front camera looks low across
  the table, so a rack hides what is behind it. When the two cameras fail, the ends are read from one camera
  where its ray meets the table plane (`point_on_table`), which read the same hidden tube three times within
  1.5 mm and 2.6 mm from what the run itself had reported.
- **The height of the point it hands to the carry.** The carry places by `flange + target - middle`, so a middle
  7.6 mm above the table pressed the tube that much into it on release and it squirted 5.8 cm from where it was
  sent; flattened onto the plane, the same carry landed 1.7 cm from it.
"""
import argparse
import json
import statistics
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
LOOKS = 3                                   # one look decides nothing
NEAR_M = 0.03                               # already at the start spot: nothing to do. 2026-12-13: with 4 cm a
                                            # tube left 1.9 cm away, leaning on the red rack, counted as there,
                                            # and the eight runs after it all stopped on the rack. 1 cm is inside
                                            # what the eye itself moves between measurements (the middle wandered
                                            # 2-3 cm tonight), so the upkeep would carry the tube before every run
                                            # for nothing; the spot is now 6 cm clear of anything, where a few cm
                                            # of slack costs a run nothing
GRAZING_DEG = 15.0                          # a ray flatter than this on the table plane is not trustworthy
AGREE_M = 0.02                              # looks whose caps fall further apart than this are not one measurement


def place_of(task_name: str, place_file: str | None = None) -> dict:
    """The task's place file (state/benchmark/places/<task>.json), or another one named in its stead.

    A place file names the arm as well as the spot, so the same task runs on either table through run.py's
    --place. The upkeep takes the same name, and then the right table's tube is carried by the right table's
    arm instead of the left one reaching for something it cannot see."""
    task = json.loads((ROOT / "benchmark" / "tasks" / f"{task_name}.json").read_text())
    name = place_file or task.get("place_file") or f"{task_name}.json"
    return json.loads((ROOT / "state" / "benchmark" / "places" / name).read_text())


def _tic():
    unit = str(ROOT / "api" / "see" / "tip-in-cameras")
    if unit not in sys.path:
        sys.path.insert(0, unit)
    import tip_in_cameras
    return tip_in_cameras


def by_both_cameras(arm: str, ends: list[str], cameras: list[str], height_m: float, looks: int = LOOKS,
                    model: str | None = None) -> list:
    """The two ends in the arm's frame, from each pair of pictures that placed both, by eye in two cameras.

    model is a site.json local_models entry, the same one the task's place file gives its judge, so the upkeep
    measures with the bench's yardstick and not with whatever model the next run is about to be given."""
    tic = _tic()
    rows = []
    for _ in range(looks):
        got = tic.ends_by_eye(arm, ends, cameras=cameras, height_m=height_m, model=model)
        print("  two cameras:", {k: got.get(k) for k in ("ok", "why", "length_m", "table_m")})
        sys.stdout.flush()
        if got.get("ok") and got.get("mark"):
            rows.append(tuple(np.asarray(p, float) for p in got["mark"]["ends_m"]))
    return rows


def by_one_camera(arm: str, ends: list[str], camera: str, height_m: float, looks: int = LOOKS,
                  model: str | None = None) -> list:
    """The same two ends from ONE camera, where each pick's ray meets the table plane."""
    tic = _tic()
    conf = tic.eye_model(model)
    rows = []
    for _ in range(looks):
        frame = tic.scene([camera])[camera]
        found = []
        for thing in ends:
            look = tic._two_looks(conf, camera, frame, thing)
            if not look.get("pick"):
                print("  one camera:", look.get("why"))
                break
            got = tic.point_on_table(arm, camera, look["pick"], height_m, frame=frame)
            if not got["ok"] or got["grazing_deg"] < GRAZING_DEG:
                print("  one camera:", got.get("why") or f"the ray meets the table at {got['grazing_deg']} deg")
                break
            found.append(np.asarray(got["point_m"], float))
        if len(found) == 2:
            print("  one camera: length_m", round(float(np.linalg.norm(found[1] - found[0])), 4))
            sys.stdout.flush()
            rows.append(tuple(found))
    return rows


def grasp_point(frame, rows: list, length_m: float, height_m: float) -> dict:
    """Where to take the lying thing, from the looks that placed both ends.

    The median of each end, then the point `length_m / 2` from the first end along the axis - the cap's pick is
    on a blue cap and steady, while the far end's runs past the thing when clutter lies beyond it (121-131 mm
    read for a 110 mm tube on 2026-12-12) - and both the point and the axis flattened onto the table plane.
    """
    cap = np.array([statistics.median(r[0][i] for r in rows) for i in (0, 1, 2)])
    far = np.array([statistics.median(r[1][i] for r in rows) for i in (0, 1, 2)])
    seen = float(np.linalg.norm(far - cap))
    apart = max(float(np.linalg.norm(np.asarray(r[0], float) - cap)) for r in rows)
    on_plane = lambda p: np.asarray(frame.robot(*frame.table(p)[:2], height_m), float)   # noqa: E731
    cap, far = on_plane(cap), on_plane(far)
    axis = (far - cap) / float(np.linalg.norm(far - cap))
    middle = cap + axis * (length_m / 2)
    return {"middle_m": middle, "axis_m": axis, "seen_length_m": round(seen, 4), "apart_m": round(apart, 4),
            "table_m": [round(float(v), 4) for v in frame.table(middle)], "looks": len(rows)}


def of_this_thing(rows: list, length_m: float) -> list:
    """The looks that are of a thing this size, each judged on its own.

    2026-12-13 23:48: three single-camera looks read this 110 mm tube 540, 118 and 128 mm long. Their median
    passed the size check at 125 mm, so the upkeep acted on all three - and the point it worked out lay 2.7 cm
    from where the tube was, over the green rack, where the hand pressed on the rack and backed off. A look that
    reads the thing five times its length is of something else and is not part of the measurement."""
    return [r for r in rows if 0.5 * length_m <= float(np.linalg.norm(np.asarray(r[1], float) -
                                                                      np.asarray(r[0], float))) <= 1.5 * length_m]


def fold_away(arm_name: str) -> None:
    """Fold the arm at its base before measuring: where it stands, it hides what is to be measured.

    2026-12-13 04:35: a reset that had stopped over the table left the hand there, and the next measurement put
    the cap's rays from the two cameras 54 mm apart - the point it worked out lay off the table altogether. With
    the arm folded, the same call put them 2.6 mm apart three times running. The task text has told every run to
    fold first since 12-12; the upkeep measured from wherever the last run had left the arm."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from hub import leases
    from hub.motion import Arm
    lease = leases.acquire(arm_name, "bench-upkeep", "fold the arm out of the cameras' way", ttl_s=600)
    try:
        got = Arm(arm_name, token=lease["token"]).park()
        print("folded away:", {k: got.get(k) for k in ("pose", "reached")})
        sys.stdout.flush()
    finally:
        leases.release(arm_name, lease["token"])


def put_back(place: dict, *, dry_run: bool = False, out: Path | None = None, frame=None) -> int:
    arm_name, cameras = place["arm"], json.loads(place["cameras"])
    ends = [place["cap_end"], place["far_end"]]
    height_m = float(place["height_m"])
    start = list(place["start_table_xy"])
    length_m = float(place["start_length_m"])
    model = (place.get("placed_at") or {}).get("model")
    second = (place.get("placed_at") or {}).get("model_second")
    out = out or ROOT / "state" / "benchmark" / "resets" / time.strftime("%Y%m%d-%H%M%S")

    fold_away(arm_name)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    if frame is None:
        from hub.calibrate_tip import TableFrame
        from hub.motion import Arm
        frame = TableFrame(Arm(arm_name))

    # The upkeep only carries the thing back; it judges nothing, so when the eye the bench judges with cannot
    # see the thing, the place file's second eye looks instead. 2026-12-13 23:24: the yardstick placed this
    # tube's two ends in 1 look of 3 and the second eye in 3 of 3 within 2.6 mm. Without this the tube stays
    # where the last run left it and every run after that measures the same unchanged scene.
    #
    # Every eye gets its turn with two cameras before any eye falls back to one, because one camera is the
    # weaker measure and a blind eye is confident in it: at 00:13 the yardstick's two single-camera looks agreed
    # with each other to 3.5 mm and lay 2.7 cm from where the tube was, so the hand pressed on the green rack.
    # The one-camera way is for a thing only one camera can see (a tube behind a rack, 2026-12-12), not for an
    # eye that cannot make out the far end in either.
    found = None
    ways = [("two cameras", lambda eye: by_both_cameras(arm_name, ends, cameras, height_m, model=eye)),
            (f"{cameras[-1]} alone", lambda eye: by_one_camera(arm_name, ends, cameras[-1], height_m, model=eye))]
    for how, look in ways:
        for eye in [m for m in (model, second) if m]:
            print(f"-- {eye}, {how}:")
            rows = look(eye)
            if len(rows) < 2:
                print(f"{eye}, {how}: placed both ends {len(rows)} times")
                continue
            of_it = of_this_thing(rows, length_m)
            if len(of_it) < 2:
                print(f"NOT THIS THING by {eye}, {how}: {len(of_it)} of {len(rows)} looks read it anywhere near "
                      f"{length_m * 1000:.0f} mm long - the rest are of something else")
                continue
            got = grasp_point(frame, of_it, length_m, height_m)
            print(f"{eye}, {how}: middle_table", got["table_m"], "the ends read", got["seen_length_m"],
                  "m apart", "looks", f"{got['looks']} of {len(rows)}", "caps", got["apart_m"], "m apart")
            if got["apart_m"] > AGREE_M:
                print(f"NOT ONE MEASUREMENT by {eye}, {how}: its looks put the cap "
                      f"{got['apart_m'] * 1000:.0f} mm apart")
                continue
            found = got
            break
        if found is not None:
            break
    if found is None:
        print("NOT MEASURED: no eye placed both ends of this thing twice")
        return 1
    away = float(np.hypot(found["table_m"][0] - start[0], found["table_m"][1] - start[1]))
    print("it lies", round(away * 100, 1), "cm from the start spot", start)
    if away <= NEAR_M:
        print("ALREADY THERE: nothing to do")
        return 0
    if dry_run:
        print("dry run: nothing moved")
        return 0

    if place["unit"] not in sys.path:
        sys.path.insert(0, place["unit"])
    from hub import leases
    from hub.motion import Arm
    import right_capped_tube as rct
    import transfer_held_tube as tht

    out.mkdir(parents=True, exist_ok=True)
    lease = leases.acquire(arm_name, "bench-upkeep", f"put the object back at {start}", ttl_s=2400)
    token = lease["token"]
    try:
        config = {"hub_root": str(ROOT), "arm": arm_name, "token": token, "cameras": [cameras[-1]],
                  "cap_m": found["middle_m"].tolist(), "body_direction": found["axis_m"].tolist(),
                  "cap_inset_m": 0, "hover_m": 0.08, "open_ratio": 0.65, "retreat_m": 0.08, "duration_s": 7}
        moved = next(s for s in rct.run(config, "approach", str(out / "approach"))["steps"] if "residual_mm" in s)
        print("residual_mm", moved["residual_mm"], "rotation_error_deg", moved["rotation_error_deg"])
        sys.stdout.flush()
        if moved["residual_mm"] > 6:
            print("TOO FAR OUT: not closing")
            return 1
        grip = rct.run(config, "close", str(out / "close"))["steps"][0]["grip"]
        print("grip", json.dumps(grip))
        sys.stdout.flush()
        if not grip.get("holding_something"):
            rct.run(config, "release", str(out / "release"))
            print("CLOSED ON NOTHING")
            return 1
        carry = dict(config, held_middle_m=found["middle_m"].tolist(), target_table_xy=start,
                     resting_height_m=height_m, clearance_m=0.06, retreat_m=0.08, open_ratio=0.65, duration_s=7)
        report = tht.carry_held_lying_to_table(
            carry, str(out / "carry"),
            lambda label, _report: {"action": "release" if label == "placed" else "continue"})
        print("carry status", report["status"], {k: v.get("error") for k, v in report["phases"].items()})
        sys.stdout.flush()
        arm = Arm(arm_name, token=token)
        arm.move_by(*(-np.asarray(arm.down_axis(), float) * 0.12))      # straight up before going home
        rct.run(config, "home", str(out / "home"))
        arm.park()
    finally:
        leases.release(arm_name, token)
        print("released")

    rows = by_both_cameras(arm_name, ends, cameras, height_m, model=model)   # where it really landed, not where it was sent
    if len(rows) < 2:
        print("PLACED, NOT CHECKED: the two cameras placed both ends", len(rows), "times")
        return 0
    landed = grasp_point(frame, rows, length_m, height_m)
    off = float(np.hypot(landed["table_m"][0] - start[0], landed["table_m"][1] - start[1]))
    print("landed_table", landed["table_m"], "the ends read", landed["seen_length_m"], "m apart",
          "off_cm", round(off * 100, 1))
    if off > NEAR_M:
        print(f"NOT AT THE START SPOT: it lies {off * 100:.1f} cm from {start}. A run that starts here measures "
              f"the bench, not the model.")
        return 2
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--task", required=True, help="a task in benchmark/tasks (its place file says the start spot)")
    ap.add_argument("--place", help="a place file in state/benchmark/places/ to use instead of the task's own, "
                                    "the same name run.py --place takes: the other table's copy of this task")
    ap.add_argument("--dry-run", action="store_true", help="measure and say where it lies; move nothing")
    args = ap.parse_args(argv)
    place = place_of(args.task, args.place)
    if "start_table_xy" not in place:
        print(f"{args.place or args.task}: its place file has no start_table_xy "
              f"(where a run is to find the object)")
        return 1
    return put_back(place, dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
