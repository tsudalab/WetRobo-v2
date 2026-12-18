"""Pairs of pictures from two cameras on the same wrist, kept as they come, for teaching the cheap one what the
other one measures.

Operator, firstbench, 2026-12-16: "I want to compare the module camera and the D405 ... they look at the same things,
so in the end I want the module camera distilled from the D405's depth, so that the cheap camera alone sees a lot
(train an AI?)". arm4 carries both: `module2` (a 1280 x 720 colour USB module) and `d405` (RealSense D405, colour
and depth at 640 x 480). The camera broker already publishes each camera's newest frame under state/frames; this
only reads those files. It takes no camera, no arm and no lease, and it moves nothing.

    python3 api/see/wrist_pair_dataset/record.py --arm arm4 --student module2 --teacher d405

One pair per new frame of the student (the modules take turns on their USB bus: a frame every 4-6 s):

    <out>/<YYYYMMDD>/<HHMMSS_mmm>.student.jpg      the student's analysis frame, unrotated
    <out>/<YYYYMMDD>/<HHMMSS_mmm>.teacher.jpg      the teacher's colour frame nearest in time
    <out>/<YYYYMMDD>/<HHMMSS_mmm>.depth.png        the teacher's depth, 16 bit, 0.1 mm per count (0 = none)
    <out>/<YYYYMMDD>/pairs.jsonl                   one line per pair: both frame times, the arm's joints, hand
                                                   position and gripper before and after the reads, whether it
                                                   was moving, the teacher's intrinsics, how much depth was valid

Every pair is kept, the moving ones too: what to train on is chosen afterwards from pairs.jsonl (`still` is true
when the joints differed by less than STILL_RAD between the two readings round the pair and the arm did not report
moving). A frame of the student that shows the same picture as the last kept one, with the arm where it was, is
skipped (SAME_RAD): an arm folded for an hour would otherwise fill the disk with one picture.

The default folder is under state/recordings, which the hub sends to the lab's archive by itself.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
FRAMES = ROOT / "state" / "frames"
STILL_RAD = 0.004          # joints this close before and after the reads: the arm stood still for the pair
SAME_RAD = 0.01            # the arm within this of the last kept pair: the same view, not kept again
TEACHER_WAIT_S = 1.0       # how long to wait for a teacher frame newer than the student's
DEPTH_COUNTS_PER_M = 10000.0


def _json(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def arm_reading(arm: str) -> dict:
    a = _json(ROOT / "state" / f"{arm}.json")
    return {"unix_s": a.get("unix_s"), "q_rad": a.get("q_rad"), "ee_xyz_m": a.get("ee_xyz_m"),
            "gripper_ratio": a.get("gripper_ratio"), "moving": a.get("moving")}


def is_still(before: dict, after: dict, tol: float = STILL_RAD) -> bool:
    qa, qb = before.get("q_rad"), after.get("q_rad")
    if not qa or not qb or before.get("moving") or after.get("moving"):
        return False
    return max(abs(x - y) for x, y in zip(qa, qb)) < tol


def same_view(q, last_q, tol: float = SAME_RAD) -> bool:
    return bool(q) and bool(last_q) and max(abs(x - y) for x, y in zip(q, last_q)) < tol


def depth_png(depth_m: np.ndarray) -> "Image.Image":
    from PIL import Image
    counts = np.nan_to_num(depth_m, nan=0.0, posinf=0.0, neginf=0.0) * DEPTH_COUNTS_PER_M
    return Image.fromarray(np.clip(np.rint(counts), 0, 65535).astype(np.uint16))


def read_depth_png(path: Path) -> np.ndarray:
    """Depth in metres (0 where the teacher had none) from a pair's depth.png."""
    from PIL import Image
    return np.asarray(Image.open(path)).astype(np.float32) / DEPTH_COUNTS_PER_M


def take_pair(arm: str, student: str, teacher: str, out: Path, student_meta: dict, frames: Path = FRAMES) -> dict:
    """Copy the student's frame and the teacher's newest colour and depth, with the arm read on both sides."""
    before = arm_reading(arm)
    t = time.time()
    stem = time.strftime("%H%M%S", time.localtime(t)) + f"_{int(t % 1 * 1000):03d}"
    day = out / time.strftime("%Y%m%d", time.localtime(t))
    day.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(frames / (student_meta.get("analysis_frame") or f"{student}.jpg"), day / f"{stem}.student.jpg")
    t0, teacher_meta = time.time(), _json(frames / f"{teacher}.json")
    while (teacher_meta.get("unix_s") or 0) < (student_meta.get("unix_s") or 0) and time.time() - t0 < TEACHER_WAIT_S:
        time.sleep(0.03)
        teacher_meta = _json(frames / f"{teacher}.json")
    shutil.copyfile(frames / (teacher_meta.get("analysis_frame") or f"{teacher}.jpg"), day / f"{stem}.teacher.jpg")
    depth = np.load(frames / f"{teacher}.depth.npy")
    depth_png(depth).save(day / f"{stem}.depth.png")
    stereo = []                                              # the teacher's two imagers, when it publishes them:
    for side in ("left", "right"):                           # a learned stereo (FoundationStereo) can then be the
        src = frames / f"{teacher}.{side}.png"               # teacher afterwards, and be redone with a better one
        if src.exists() and teacher_meta.get("stereo"):       # only while it publishes them: on USB 2 the D405 gives
            shutil.copyfile(src, day / f"{stem}.{side}.png")  # none, and the files of its last USB 3 day stay behind
            stereo.append(side)
    teacher_after = _json(frames / f"{teacher}.json")
    after = arm_reading(arm)
    row = {"stem": stem, "unix_s": round(t, 3), "arm": arm, "student": student, "teacher": teacher,
           "student_unix_s": student_meta.get("unix_s"), "teacher_unix_s": teacher_meta.get("unix_s"),
           "teacher_unix_s_after": teacher_after.get("unix_s"),      # the three teacher files are not read at one instant
           "arm_before": before, "arm_after": after, "still": is_still(before, after),
           "depth_valid_fraction": round(float((depth > 0).mean()), 4),
           "teacher_intrinsics": teacher_meta.get("intrinsics"),
           "teacher_stereo": teacher_meta.get("stereo") if len(stereo) == 2 else None}
    with (day / "pairs.jsonl").open("a") as f:
        f.write(json.dumps(row) + "\n")
    return row


def record(arm: str, student: str, teacher: str, out: Path, hours: float = 0.0, frames: Path = FRAMES) -> int:
    seen, last_q, kept, end = None, None, 0, (time.time() + hours * 3600 if hours else None)
    while end is None or time.time() < end:
        meta = _json(frames / f"{student}.json")
        stamp = meta.get("unix_s")
        if stamp and stamp != seen and not meta.get("error"):
            seen = stamp
            if _json(frames / f"{teacher}.json").get("error"):   # the teacher is off (D405 off its USB, 2026-12-17
                time.sleep(0.2)                                  # 06:01): its files are its last ones, not this
                continue                                         # moment's - no pair
            q = arm_reading(arm).get("q_rad")
            if not same_view(q, last_q):
                try:
                    row = take_pair(arm, student, teacher, out, meta, frames)
                    last_q, kept = q, kept + 1
                    if kept % 50 == 1:
                        print(time.strftime("%H:%M:%S"), f"{kept} pairs; last {row['stem']} still={row['still']} "
                              f"depth {row['depth_valid_fraction']:.0%}", flush=True)
                except (OSError, ValueError) as e:              # a file replaced while it was read: the next frame
                    print(time.strftime("%H:%M:%S"), "pair skipped:", type(e).__name__, e, flush=True)
        time.sleep(0.2)
    return kept


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--arm", required=True)
    p.add_argument("--student", required=True, help="the cheap camera on that arm's wrist")
    p.add_argument("--teacher", required=True, help="the depth camera on the same wrist")
    p.add_argument("--out", type=Path)
    p.add_argument("--hours", type=float, default=0.0, help="stop after this long (default: until stopped)")
    a = p.parse_args(argv)
    out = a.out or ROOT / "state" / "recordings" / "wrist_pairs" / f"{a.arm}_{a.student}_{a.teacher}"
    print(f"pairs of {a.student} and {a.teacher} on {a.arm} -> {out}", flush=True)
    print(record(a.arm, a.student, a.teacher, out, a.hours), "pairs", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
