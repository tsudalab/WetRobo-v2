"""A camera that is not a camera: the FoundationStereo depth of a stereo camera, published like any camera's picture.

Operator, firstbench, 2026-12-16: 「次左テーブルで動画投稿するときはFoundationStereo の映像も出して5画面に」 - show the
FoundationStereo picture in left-table videos, five panels. The recorder films whatever publishes
state/frames/<name>.jpg, so this publishes one: the depth of `--source` (d405), coloured near-to-far, about once a
second while an arm of that camera's table is leased (a picture nobody films costs GPU time for nothing).

    python3 api/see/stereo_depth/fs_stream.py --camera d405_fs --source d405

The camera daemon starts it for a registry entry of kind "derived" (site/registry/devices.json: "script", "args").
When the depth server does not answer, the frame's json says so (and the panel keeps its last picture); it never
shows the camera's own depth in its place.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from io import BytesIO
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))
import depth as stereo  # noqa: E402

FRAMES = ROOT / "state" / "frames"
NEAR_M, FAR_M = 0.07, 0.60                               # the D405 works from 7 cm; the table is within 60 cm


def span(depth: np.ndarray) -> tuple[float, float]:
    """The near and far ends of the colours for this picture: its own 2nd to 98th percentile, rounded out to whole
    centimetres and never narrower than 6 cm. With one fixed span (7-60 cm) a hand 15 cm over the table was all one
    orange (the first five-panel video, 2026-12-16); the span is written on the picture, so it can move."""
    v = depth[depth > 0]
    if v.size < 100:
        return NEAR_M, FAR_M
    lo, hi = np.percentile(v, [2, 98])
    lo, hi = np.floor(lo * 100) / 100, np.ceil(hi * 100) / 100
    if hi - lo < 0.06:
        hi = lo + 0.06
    return float(lo), float(min(hi, 1.5))


def colourise(depth: np.ndarray, near: float | None = None, far: float | None = None) -> np.ndarray:
    """RGB picture of a depth picture: near red, far blue (turbo), nothing black, with its scale written in."""
    import cv2
    if near is None or far is None:
        near, far = span(depth)
    x = np.clip((far - depth) / (far - near), 0.0, 1.0)
    rgb = cv2.cvtColor(cv2.applyColorMap((x * 255).astype(np.uint8), cv2.COLORMAP_TURBO), cv2.COLOR_BGR2RGB)
    rgb[depth <= 0] = 0
    label = f"FoundationStereo depth: red {near * 100:.0f} cm - blue {far * 100:.0f} cm"
    cv2.rectangle(rgb, (0, 0), (rgb.shape[1], 22), (0, 0, 0), -1)
    cv2.putText(rgb, label, (6, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    return rgb


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def table_leased(source: str) -> bool:
    """Is an arm of the source camera's table leased now? (Unknown table: yes, so the picture is never lost.)"""
    try:
        from hub import leases, registry
        arm = next((c.get("wrist_of") for c in registry.devices()["cameras"].values() if c.get("name") == source), None)
        tables = {p.stem: json.loads(p.read_text()).get("table") for p in (ROOT / "site" / "arms").glob("*.json")}
        if not arm or not tables.get(arm):
            return True
        return any(tables.get(a) == tables[arm] for a in leases.all_leases())
    except Exception:                                    # noqa: BLE001
        return True


def publish(name: str, source: str, n: int, frames: Path = FRAMES, ask=stereo.fs_depth) -> dict:
    from PIL import Image
    meta = {"camera": name, "source": "derived", "of": source, "unix_s": time.time(), "frames_published": n,
            "error": None, "analysis_frame": f"{name}.analysis.jpg", "display_rotated_cw_deg": 0}
    try:
        got = ask(source)
    except Exception as exc:                             # noqa: BLE001 - said in the frame's json
        meta["error"] = str(exc)[:240]
        _write(frames / f"{name}.json", json.dumps(meta).encode())
        return meta
    buf = BytesIO()
    Image.fromarray(colourise(got["depth"])).save(buf, "JPEG", quality=85)
    _write(frames / f"{name}.jpg", buf.getvalue())
    _write(frames / f"{name}.analysis.jpg", buf.getvalue())
    meta.update(unix_s=float(got["unix_s"]), frames_published=n + 1, seconds=got["seconds"],
                rgb_shape=[*got["depth"].shape, 3],
                depth_valid_fraction=round(float((got["depth"] > 0).mean()), 4))
    _write(frames / f"{name}.json", json.dumps(meta).encode())
    return meta


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--camera", required=True, help="the name this picture is published under")
    p.add_argument("--source", default="d405")
    p.add_argument("--every-s", type=float, default=1.0)
    p.add_argument("--always", action="store_true", help="also while no arm of the table is leased")
    a, _ = p.parse_known_args(argv)                      # the camera daemon passes its own options too
    n, said = 0, None
    while True:
        t0 = time.time()
        if a.always or table_leased(a.source):
            meta = publish(a.camera, a.source, n)
            n = meta["frames_published"]
            if meta["error"] != said:                    # a fault is said once, and once more when it clears
                print(json.dumps({"camera": a.camera, "state": meta["error"] or "publishing"}), flush=True)
                said = meta["error"]
            wait = a.every_s if not meta["error"] else 10.0
        else:
            wait = 2.0
        time.sleep(max(0.2, wait - (time.time() - t0)))


if __name__ == "__main__":
    sys.exit(main())
