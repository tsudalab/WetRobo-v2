"""Keep one stereo sample of a depth camera: its left and right pictures, its colour, the depth it computed
itself, and what a GPU machine needs to compute the depth again (fs_infer.py, NVIDIA FoundationStereo).

    python3 api/see/stereo_depth/capture.py --camera d405 --out <folder> [--name hoverA]

The camera daemon publishes <camera>.left.png and <camera>.right.png beside the usual files when the camera's
registry entry says "stereo_pair": true (site/registry/devices.json). This only copies those files: no camera,
no arm, no lease.

    <out>/<name>/left.png, right.png     the two imagers, rectified, as published
    <out>/<name>/colour.jpg              the colour picture (the D405's colour comes from its left imager)
    <out>/<name>/depth_camera.npy        the depth the camera computed, metres, aligned to colour
    <out>/<name>/stereo.json             fx, fy, cx, cy of the left imager, baseline_m, the frame time, and the arm's
                                         joints and hand position when --arm is given
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FRAMES = ROOT / "state" / "frames"


def capture(camera: str, out: Path, name: str | None = None, arm: str | None = None, frames: Path = FRAMES,
            fresh_s: float = 3.0) -> dict:
    meta = json.loads((frames / f"{camera}.json").read_text())
    stereo = meta.get("stereo")
    if not stereo:
        raise SystemExit(f"{camera} publishes no left/right pictures: set \"stereo_pair\": true in its registry entry")
    age = time.time() - float(meta.get("unix_s") or 0)
    if age > fresh_s:
        raise SystemExit(f"{camera}'s newest frame is {age:.1f} s old: is its daemon running?")
    folder = Path(out) / (name or time.strftime("%H%M%S"))
    folder.mkdir(parents=True, exist_ok=True)
    for src, dst in ((f"{camera}.left.png", "left.png"), (f"{camera}.right.png", "right.png"),
                     (meta.get("analysis_frame") or f"{camera}.jpg", "colour.jpg"), (f"{camera}.depth.npy", "depth_camera.npy")):
        shutil.copyfile(frames / src, folder / dst)
    row = {"camera": camera, "unix_s": meta.get("unix_s"), **stereo, "colour_intrinsics": meta.get("intrinsics")}
    if arm:
        a = json.loads((ROOT / "state" / f"{arm}.json").read_text())
        row["arm"] = {"name": arm, "q_rad": a.get("q_rad"), "ee_xyz_m": a.get("ee_xyz_m"), "moving": a.get("moving")}
    (folder / "stereo.json").write_text(json.dumps(row, indent=1))
    return {"sample": str(folder), **{k: row[k] for k in ("fx", "baseline_m")}}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--camera", required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--name")
    p.add_argument("--arm")
    a = p.parse_args(argv)
    print(json.dumps(capture(a.camera, a.out, a.name, a.arm)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
