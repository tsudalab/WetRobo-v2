"""The sheet of a table's other cameras: built from the broker's files alone, fresh views only."""
import importlib.util
import io
import json
import time
from pathlib import Path

from PIL import Image

spec = importlib.util.spec_from_file_location("table_sheet", Path(__file__).with_name("table_sheet.py"))
table_sheet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(table_sheet)


def _frame(folder: Path, name: str, size, colour, t: float, rotated: int = 0, error=None):
    Image.new("RGB", size, colour).save(folder / f"{name}.analysis.jpg")
    (folder / f"{name}.json").write_text(json.dumps({"unix_s": t, "error": error, "display_rotated_cw_deg": rotated,
                                                    "analysis_frame": f"{name}.analysis.jpg"}))


def test_fresh_views_are_shown_upright_and_old_or_broken_ones_are_named(tmp_path):
    now = time.time()
    _frame(tmp_path, "head", (640, 480), (200, 0, 0), now - 2)
    _frame(tmp_path, "phone5", (480, 640), (0, 200, 0), now - 3, rotated=90)
    _frame(tmp_path, "module3", (640, 360), (0, 0, 200), now - 300)
    _frame(tmp_path, "realsense", (640, 480), (9, 9, 9), now - 1, error="no device")
    jpeg, info = table_sheet.sheet("module4", frames=tmp_path, now=now,
                                   cameras=["head", "phone5", "module3", "realsense", "module4", "gone"])
    assert info["table_views"] == ["head", "phone5"]
    assert set(info["not_shown"]) == {"module3", "realsense", "gone"} and "300 s old" in info["not_shown"]["module3"]
    page = Image.open(io.BytesIO(jpeg))
    assert page.size == (2 * table_sheet.CELL[0], table_sheet.CELL[1] + 18)
    r, g, b = page.getpixel((table_sheet.CELL[0] // 2, 18 + table_sheet.CELL[1] // 2))
    assert r > 150 and g < 60                                   # head's view, left
    r, g, b = page.getpixel((table_sheet.CELL[0] + table_sheet.CELL[0] // 2, 18 + table_sheet.CELL[1] // 2))
    assert g > 150 and r < 60                                   # phone5's, turned: wider than tall on the sheet


def test_nothing_to_show_gives_no_picture(tmp_path):
    jpeg, info = table_sheet.sheet("head", frames=tmp_path, cameras=["phone5"])
    assert jpeg is None and info == {"table_views": [], "not_shown": {"phone5": "no frame published"}}


def test_depth_sheet_shows_only_cameras_with_depth(tmp_path):
    """Operator, 2026-12-16: every camera that has depth gives its depth picture too, on a sheet of its own."""
    import io, json
    import numpy as np
    from PIL import Image
    import table_sheet
    now = 1000.0
    for name, depth in (("a", np.tile(np.linspace(0.2, 0.6, 64, dtype=np.float32), (48, 1))), ("b", None),
                        ("c", np.zeros((48, 64), np.float32))):
        (tmp_path / f"{name}.json").write_text(json.dumps({"unix_s": now - 1}))
        if depth is not None:
            np.save(tmp_path / f"{name}.depth.npy", depth)
    jpeg, info = table_sheet.depth_sheet("a", frames=tmp_path, now=now, cameras=["a", "b", "c"])
    assert list(info["depth_views"]) == ["a"] and set(info["no_depth"]) == {"b", "c"}
    near, far = info["depth_views"]["a"]
    assert 0.2 <= near < 0.25 and 0.55 < far <= 0.6
    page = Image.open(io.BytesIO(jpeg)).convert("RGB")
    left, right = page.getpixel((20, 150)), page.getpixel((380, 150))
    assert left[0] > left[2] and right[2] > right[0]          # near red, far blue
    assert table_sheet.depth_sheet("b", frames=tmp_path, now=now, cameras=["b"])[0] is None
