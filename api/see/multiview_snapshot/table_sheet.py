"""The other cameras of the table, on one small sheet, to go with a picture taken from one camera.

Operator, firstbench, 2026-12-16: "what bothers me in many scenes is that the cameras that could be used are not
used. Can every picture taken come with the pictures of all the cameras of that table?" An agent that looks
through one camera decides from that one view: a tube hidden behind a rack in it, a flask near the table's edge,
a hand covering the target were each plain in another camera at the same moment.

    sheet("head") -> (JPEG bytes, {"table_views": ["phone5", "module3", ...], "not_shown": {"realsense": "why"}})

It reads only the camera broker's newest frames (state/frames): no camera is taken, nothing moves, and it costs a
few hundredths of a second. Each view is turned the way people see it and carries its camera's name and the age
of its frame. A camera whose newest frame is older than MAX_AGE_S, or that reports an error, is left out and
named with the reason: an old picture beside a fresh one says a thing is where it no longer is.

The sheet is for noticing, not for measuring: the views are shrunk. To measure, look through that camera itself.

    depth_sheet("head") -> (JPEG bytes, {"depth_views": {"head": [near_m, far_m], ...}, "no_depth": {...}})

Operator, 2026-12-16: "with the pictures, hand over the depth of every camera that has depth, separately, at the
same time." The second sheet holds the depth picture of each camera of the table that measures depth (the asked
camera too), coloured near red to far blue (by ratio) over that picture's own 2nd-98th percentile, with the span written on
it; black is no depth. A clear thing shows as the table behind it: the sheet lets that be seen, it does not fix it.
"""
from __future__ import annotations

import io
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FRAMES = ROOT / "state" / "frames"
MAX_AGE_S = 30.0           # the wrist modules take turns on one USB bus: a frame each every 4-6 s
CELL = (400, 300)          # one view on the sheet, pixels
COLUMNS = 3
ROTATE = {90: "ROTATE_270", 180: "ROTATE_180", 270: "ROTATE_90"}   # PIL transposes turn counter-clockwise


def tables_of(camera: str) -> set:
    """The tables this camera's picture covers; a wrist camera's table is its arm's."""
    from hub import registry
    seen = set(registry.camera_tables().get(camera) or ())
    for cam in registry.devices().get("cameras", {}).values():
        if cam.get("name") == camera and cam.get("wrist_of"):
            seen |= {a.get("table") for a in registry.arms() if a["name"] == cam["wrist_of"] and a.get("table")}
    return seen


def others(camera: str) -> list[str]:
    """Every other camera that sees a table this camera sees."""
    from hub import registry
    tables = tables_of(camera)
    return [c for c in registry.cameras_seeing(sorted(tables)) if c != camera] if tables else []


def _view(name: str, frames: Path, now: float, max_age_s: float):
    """(upright picture, age in seconds) of a camera's newest frame, or (None, why not)."""
    from PIL import Image
    try:
        meta = json.loads((frames / f"{name}.json").read_text())
    except (OSError, ValueError):
        return None, "no frame published"
    if meta.get("error"):
        return None, f"camera error: {str(meta['error'])[:60]}"
    age = max(0.0, now - float(meta.get("unix_s") or 0))
    if age > max_age_s:
        return None, f"newest frame is {age:.0f} s old"
    for path in (frames / (meta.get("analysis_frame") or f"{name}.analysis.jpg"), frames / f"{name}.jpg"):
        try:
            picture = Image.open(path).convert("RGB")
        except (OSError, ValueError):
            continue
        turn = ROTATE.get(int(meta.get("display_rotated_cw_deg") or 0))
        return (picture.transpose(getattr(Image.Transpose, turn)) if turn else picture), age
    return None, "its picture could not be read"


def sheet(camera: str, frames: Path = FRAMES, now: float | None = None, max_age_s: float = MAX_AGE_S,
          cameras: list[str] | None = None):
    """(JPEG, info) of the other cameras of `camera`'s table now; (None, info) when there is none to show."""
    from PIL import Image, ImageDraw
    now = time.time() if now is None else now
    names = others(camera) if cameras is None else [c for c in cameras if c != camera]
    shown, not_shown = [], {}
    for name in names:
        picture, got = _view(name, frames, now, max_age_s)
        if picture is None:
            not_shown[name] = got
            continue
        picture.thumbnail(CELL)
        shown.append((name, picture, got))
    info = {"table_views": [n for n, _, _ in shown], "not_shown": not_shown}
    if not shown:
        return None, info
    columns = min(COLUMNS, len(shown))
    rows = -(-len(shown) // columns)
    page = Image.new("RGB", (columns * CELL[0], rows * (CELL[1] + 18)), (24, 24, 24))
    draw = ImageDraw.Draw(page)
    for i, (name, picture, age) in enumerate(shown):
        x, y = (i % columns) * CELL[0], (i // columns) * (CELL[1] + 18)
        draw.text((x + 4, y + 3), f"{name}  ({age:.0f} s ago)", fill=(255, 255, 255))
        page.paste(picture, (x + (CELL[0] - picture.width) // 2, y + 18 + (CELL[1] - picture.height) // 2))
    out = io.BytesIO()
    page.save(out, "JPEG", quality=80)
    return out.getvalue(), info


def depth_span(depth) -> tuple[float, float] | None:
    """The near and far ends of the colours, metres: the picture's own 2nd and 98th percentile of valid depth."""
    import numpy as np
    valid = depth[np.isfinite(depth) & (depth > 0)]
    if valid.size < 50:
        return None
    near, far = (float(v) for v in np.percentile(valid, [2, 98]))
    return near, max(far, near + 0.02)


def depth_picture(depth, span):
    """RGB of a depth array (metres): near red, far blue, no depth black."""
    import numpy as np
    from PIL import Image
    near, far = span
    ok = np.isfinite(depth) & (depth > 0)
    # by ratio, not by difference: a wrist camera sees 9 cm to 4 m, and evenly spread colours gave the whole bench
    # one orange with the room behind it taking the rest (first live sheet, 2026-12-16)
    x = np.clip(np.log(np.where(ok, np.maximum(depth, near), near) / near) / np.log(far / near), 0, 1)
    stops = np.array([[200, 30, 30], [240, 140, 30], [240, 230, 60], [60, 200, 110], [40, 150, 220], [40, 50, 160]], float)
    at = x * (len(stops) - 1)
    low = np.minimum(at.astype(int), len(stops) - 2)
    rgb = stops[low] + (stops[low + 1] - stops[low]) * (at - low)[..., None]
    rgb[~ok] = 0
    return Image.fromarray(rgb.astype(np.uint8))


def _depth_view(name: str, frames: Path, now: float, max_age_s: float):
    """(upright depth picture, (near, far)) of a camera's newest depth, or (None, why not)."""
    import numpy as np
    from PIL import Image
    try:
        meta = json.loads((frames / f"{name}.json").read_text())
    except (OSError, ValueError):
        return None, "no frame published"
    age = max(0.0, now - float(meta.get("unix_s") or 0))
    if meta.get("error") or age > max_age_s:
        return None, "camera error" if meta.get("error") else f"newest frame is {age:.0f} s old"
    try:
        depth = np.load(frames / f"{name}.depth.npy").astype(np.float32)
    except (OSError, ValueError):
        return None, "no depth"
    span = depth_span(depth)
    if span is None:
        return None, "no depth"
    picture = depth_picture(depth, span)
    turn = ROTATE.get(int(meta.get("display_rotated_cw_deg") or 0))
    return (picture.transpose(getattr(Image.Transpose, turn)) if turn else picture), span


def depth_sheet(camera: str, frames: Path = FRAMES, now: float | None = None, max_age_s: float = MAX_AGE_S,
                cameras: list[str] | None = None):
    """(JPEG, info) of the depth pictures of `camera` and of its table's other cameras; (None, info) with none."""
    from PIL import Image, ImageDraw
    now = time.time() if now is None else now
    names = [camera] + others(camera) if cameras is None else list(cameras)
    shown, none = [], {}
    for name in names:
        picture, got = _depth_view(name, frames, now, max_age_s)
        if picture is None:
            none[name] = got
            continue
        shown.append((name, picture.resize(_fit(picture.size)), got))
    info = {"depth_views": {n: [round(s[0], 3), round(s[1], 3)] for n, _, s in shown}, "no_depth": none}
    if not shown:
        return None, info
    columns = min(COLUMNS, len(shown))
    rows = -(-len(shown) // columns)
    page = Image.new("RGB", (columns * CELL[0], rows * (CELL[1] + 18)), (24, 24, 24))
    draw = ImageDraw.Draw(page)
    for i, (name, picture, (near, far)) in enumerate(shown):
        x, y = (i % columns) * CELL[0], (i // columns) * (CELL[1] + 18)
        draw.text((x + 4, y + 3), f"{name} depth: red {near * 100:.0f} cm - blue {far * 100:.0f} cm, black none",
                  fill=(255, 255, 255))
        page.paste(picture, (x + (CELL[0] - picture.width) // 2, y + 18 + (CELL[1] - picture.height) // 2))
    out = io.BytesIO()
    page.save(out, "JPEG", quality=85)
    return out.getvalue(), info


def _fit(size: tuple[int, int]) -> tuple[int, int]:
    """The size that fills one cell without changing the picture's shape (a phone's depth is 256 x 192: enlarged)."""
    k = min(CELL[0] / size[0], CELL[1] / size[1])
    return max(1, round(size[0] * k)), max(1, round(size[1] * k))
