"""Look at the bench without moving: save fresh pictures of the cameras, and cut-outs blown up with a pixel grid
(in the camera's own pixels, also when the cut-out is turned upright) so a point can be picked by eye and given
to over_open_vessel.py as a pick. Moves nothing.

    python look.py --out run01/look0 [--crop head 380 300 560 480 --turn ccw] [--arms arm1 arm2]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import bench


def grid_crop(image_path, box, out_path, scale: int = 5, step: int = 20, turn: str | None = None) -> str:
    """Cut box (x0, y0, x1, y1) out of a picture, enlarge it, draw a grid labelled in the picture's own pixels,
    and turn it ("cw"/"ccw") so it reads upright. Labels: x in red, y in blue."""
    import cv2
    img = cv2.imread(str(image_path))
    x0, y0, x1, y1 = [int(v) for v in box]
    cut = cv2.resize(img[y0:y1, x0:x1], None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    for gx in range((x0 // step + 1) * step, x1, step):
        cv2.line(cut, ((gx - x0) * scale, 0), ((gx - x0) * scale, cut.shape[0]), (0, 255, 255), 1)
    for gy in range((y0 // step + 1) * step, y1, step):
        cv2.line(cut, (0, (gy - y0) * scale), (cut.shape[1], (gy - y0) * scale), (255, 255, 0), 1)
    if turn:
        cut = cv2.rotate(cut, cv2.ROTATE_90_CLOCKWISE if turn == "cw" else cv2.ROTATE_90_COUNTERCLOCKWISE)
    h, w = cut.shape[:2]

    def where(gx, gy):                                    # picture pixel -> pixel of the turned cut-out
        cx, cy = (gx - x0) * scale, (gy - y0) * scale
        if turn == "cw":
            return (y1 - y0) * scale - cy, cx
        if turn == "ccw":
            return cy, (x1 - x0) * scale - cx
        return cx, cy

    for gx in range((x0 // step + 1) * step, x1, step):
        px, py = where(gx, y0)
        px, py = (px, 12) if turn is None else ((4, py) if turn == "ccw" else (w - 34, py))
        cv2.putText(cut, str(gx), (int(px) + 2, int(py) - 2 if turn else 12), 0, 0.45, (0, 0, 255), 1)
    for gy in range((y0 // step + 1) * step, y1, step):
        px, py = where(x0, gy)
        px, py = (2, py) if turn is None else (px, h - 4)
        cv2.putText(cut, str(gy), (int(px) + 2, int(py) - 2), 0, 0.45, (255, 0, 0), 1)
    cv2.imwrite(str(out_path), cut)
    return str(out_path)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--tag", default="look")
    ap.add_argument("--crop", nargs=5, action="append", default=[], metavar=("CAMERA", "X0", "Y0", "X1", "Y1"))
    ap.add_argument("--turn", default=None)
    ap.add_argument("--scale", type=int, default=5)
    ap.add_argument("--cameras", nargs="*", default=bench.FIXED + ["module3", "module4"])
    a = ap.parse_args()
    out = Path(a.out)
    got = bench.pictures(out, a.tag, cameras=a.cameras)
    for cam, *box in a.crop:
        turn = a.turn or {"head": "ccw", "phone5": "cw"}.get(cam)
        got[f"{cam}_crop"] = grid_crop(got[cam], box, out / f"{a.tag}-{cam}-crop-{box[0]}-{box[1]}.jpg", a.scale, turn=turn)
    print(bench.jsonable(got))
