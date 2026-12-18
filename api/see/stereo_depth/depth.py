"""One call: the depth picture of a stereo camera right now, computed by FoundationStereo on a GPU machine.

    from depth import fs_depth, point_xyz
    got = fs_depth("d405")                 # {"depth": HxW float32 metres (left imager), "fx","fy","cx","cy", "unix_s", "seconds"}
    xyz = point_xyz(got, u, v)             # metres in the camera frame (x right, y down, z forward), median of a 7x7 patch

    python3 api/see/stereo_depth/depth.py --camera d405 --at 320 240 [--save out.npy]

Operator, firstbench, 2026-12-16: "if its accuracy is good the arm could move once and grasp". The D405's own depth
looks through clear plastic and leaves holes on plain surfaces; this asks the learned matcher instead. On the D405
the colour picture comes from the same left imager, so a pixel marked in the colour picture is (to within its small
crop difference: check `colour_intrinsics`) the same pixel here.

The server is api/see/stereo_depth/fs_server.py on the cluster, reached through a tunnel on this machine
(STEREO_DEPTH_URL, default http://127.0.0.1:18777). The camera must publish its pair ("stereo_pair": true in
site/registry/devices.json). No arm, no lease. If the server is not reachable this says so; it does not fall back to
the camera's own depth silently.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
FRAMES = ROOT / "state" / "frames"
URL = os.environ.get("STEREO_DEPTH_URL", "http://127.0.0.1:18777")


def read_pair(camera: str, frames: Path = FRAMES, fresh_s: float = 3.0) -> dict:
    from PIL import Image
    for _ in range(3):                                   # the two files are replaced one after the other
        meta = json.loads((frames / f"{camera}.json").read_text())
        stereo = meta.get("stereo")
        if not stereo:
            raise RuntimeError(f"{camera} publishes no left/right pictures (\"stereo_pair\": true in its registry entry)")
        if time.time() - float(meta.get("unix_s") or 0) > fresh_s:
            raise RuntimeError(f"{camera}'s newest frame is old: is its daemon running?")
        left = np.asarray(Image.open(frames / stereo["left"]))
        right = np.asarray(Image.open(frames / stereo["right"]))
        again = json.loads((frames / f"{camera}.json").read_text())
        if again.get("unix_s") == meta.get("unix_s") and left.shape == right.shape:
            break
    return {"left": left, "right": right, "unix_s": meta["unix_s"], "colour_intrinsics": meta.get("intrinsics"),
            **{k: stereo[k] for k in ("fx", "fy", "cx", "cy", "baseline_m")}}


def ask(left: np.ndarray, right: np.ndarray, fx: float, baseline_m: float, iters: int = 32, url: str = URL,
        timeout_s: float = 60.0) -> tuple[np.ndarray, float]:
    body = io.BytesIO()
    np.savez(body, left=left, right=right, fx=fx, baseline_m=baseline_m, iters=iters)
    req = urllib.request.Request(url + "/depth", data=body.getvalue(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as r:
            return np.load(io.BytesIO(r.read())), float(r.headers.get("X-Seconds") or 0)
    except OSError as exc:
        raise RuntimeError(f"the stereo depth server at {url} did not answer ({exc}); the camera's own depth was NOT "
                           "used instead") from exc


def fs_depth(camera: str = "d405", iters: int = 32) -> dict:
    pair = read_pair(camera)
    t0 = time.time()
    depth, gpu_s = ask(pair["left"], pair["right"], pair["fx"], pair["baseline_m"], iters)
    return {"depth": depth, "seconds": round(time.time() - t0, 2), "gpu_seconds": gpu_s, "camera": camera,
            **{k: pair[k] for k in ("fx", "fy", "cx", "cy", "baseline_m", "unix_s", "colour_intrinsics")}}


def point_xyz(got: dict, u: float, v: float, patch: int = 7) -> list[float] | None:
    """The 3D point seen at pixel (u, v) of the left picture: median depth of the patch, None if nothing there."""
    d, h = got["depth"], patch // 2
    u0, v0 = int(round(u)), int(round(v))
    win = d[max(0, v0 - h):v0 + h + 1, max(0, u0 - h):u0 + h + 1]
    win = win[win > 0]
    if not win.size:
        return None
    z = float(np.median(win))
    return [round((u - got["cx"]) * z / got["fx"], 5), round((v - got["cy"]) * z / got["fy"], 5), round(z, 5)]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--camera", default="d405")
    p.add_argument("--at", type=float, nargs=2, metavar=("U", "V"))
    p.add_argument("--iters", type=int, default=32)
    p.add_argument("--save", type=Path)
    a = p.parse_args(argv)
    got = fs_depth(a.camera, a.iters)
    if a.save:
        np.save(a.save, got["depth"])
    d = got["depth"]
    out = {"seconds": got["seconds"], "gpu_seconds": got["gpu_seconds"], "valid_fraction": round(float((d > 0).mean()), 3)}
    if a.at:
        out["xyz_m"] = point_xyz(got, *a.at)
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
