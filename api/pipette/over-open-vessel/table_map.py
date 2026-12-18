"""Bird's-eye picture of the table from one calibrated camera: every table point (forward, left of an arm's base,
`hub.calibrate_tip.TableFrame`) takes the colour the camera sees there, with a 5 cm grid and both arm bases drawn.
Things that stand up smear away from the camera; footprints on the table are where they are drawn. Moves nothing.
Used to choose where to drag a rack and where to put a cap down (2026-12-16, right table, phone5 and head).

    python table_map.py --arm arm1 --camera phone5 --out DIR [--height 0.0]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p / "hub" / "vision.py").is_file())
sys.path[:0] = [str(ROOT), str(ROOT / "api" / "see" / "tip-in-cameras")]

MM_PER_PX = 1.0


def table_map(arm_name: str, camera: str, height_m: float = 0.0, forward=(0.0, 0.75), left=(-0.45, 0.75),
              marks=None):
    """(image BGR, to_px) where to_px(forward, left) gives the map pixel. `marks`: {label: (forward, left)}."""
    import cv2
    import tip_in_cameras as tic
    from hub import vision
    from hub.calibrate_tip import TableFrame
    from hub.motion import Arm
    arm = Arm(arm_name)
    tf = TableFrame(arm)
    frame = vision.snapshot(camera)
    T = np.linalg.inv(tic.transform(camera, arm_name))
    fs = np.arange(forward[1], forward[0], -MM_PER_PX / 1000.0)          # forward up the picture
    ls = np.arange(left[1], left[0], -MM_PER_PX / 1000.0)                # left on the left
    F, L = np.meshgrid(fs, ls, indexing="ij")
    pts = tf.origin + F[..., None] * tf.forward + L[..., None] * tf.left + height_m * tf.up
    cam = pts @ T[:3, :3].T + T[:3, 3]
    u = (frame.fx * cam[..., 0] / cam[..., 2] + frame.cx).astype(np.float32)
    v = (frame.fy * cam[..., 1] / cam[..., 2] + frame.cy).astype(np.float32)
    img = cv2.remap(cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR), u, v, cv2.INTER_LINEAR)

    def to_px(f, l):
        return int(round((left[1] - l) * 1000 / MM_PER_PX)), int(round((forward[1] - f) * 1000 / MM_PER_PX))

    for f in np.arange(0.0, forward[1] + 1e-6, 0.05):
        cv2.line(img, to_px(f, left[0]), to_px(f, left[1]), (0, 255, 255), 1)
        cv2.putText(img, f"F{f:.2f}", (2, to_px(f, 0)[1] - 2), 0, 0.4, (0, 0, 255), 1)
    for l in np.arange(-0.4, left[1] + 1e-6, 0.05):
        cv2.line(img, to_px(forward[0], l), to_px(forward[1], l), (0, 255, 255), 1)
        cv2.putText(img, f"L{l:.2f}", (to_px(0, l)[0] + 2, 12), 0, 0.4, (0, 0, 255), 1)
    for label, (f, l) in (marks or {}).items():
        cv2.circle(img, to_px(f, l), 6, (0, 0, 255), 2)
        cv2.putText(img, label, (to_px(f, l)[0] + 8, to_px(f, l)[1]), 0, 0.5, (0, 0, 255), 1)
    return img, to_px


if __name__ == "__main__":
    import cv2
    ap = argparse.ArgumentParser()
    ap.add_argument("--arm", default="arm1")
    ap.add_argument("--camera", default="phone5")
    ap.add_argument("--height", type=float, default=0.0)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    img, _ = table_map(a.arm, a.camera, a.height, marks={"arm1": (0, 0), "arm2": (0.02, 0.582)} if a.arm == "arm1" else None)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    path = Path(a.out) / f"map-{a.arm}-{a.camera}-h{int(a.height * 1000)}.jpg"
    cv2.imwrite(str(path), img)
    print(path)
