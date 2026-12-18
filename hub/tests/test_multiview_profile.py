"""snapshot_all must not need a Piper-style frame block in the arm profile (SO-101, 2026-11-09)."""
import ast
from pathlib import Path


def test_vertical_read_tolerates_missing_frame():
    src = (Path(__file__).resolve().parents[1] / "multiview.py").read_text()
    assert "robot.profile['frame']['vertical_m']" not in src
    assert ".get('frame')" in src
    ast.parse(src)
