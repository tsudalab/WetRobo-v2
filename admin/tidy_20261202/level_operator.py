"""Bring the operator's workspace and the common tree level, unit by unit (2026-12-02).

The common tree had received, over two months, only the paths the operator's agent asked to promote; the
workspace kept the rest — 542 programs and notes the shared scripts and skills refer to — and for 29 files the
two had drifted apart. Working material only (hub/commontree.py working()): run records stay in the workspace.

    only in the workspace          -> into api/<area>/<unit>/
    differs, workspace is later    -> into api/ (every line only the common copy had was read: all superseded)
    differs, common is later       -> into the workspace (COMMON_IS_LATER: fixes made in the common tree)
    only in the common tree        -> into the workspace

Four test files find the hub by counting folders above them; the count differs by two between the trees.
Nothing is removed on either side. Run from the hub's root; --dry lists.
"""
import json, shutil, sys
from pathlib import Path
ROOT = Path(".").resolve(); sys.path.insert(0, str(ROOT))
from hub import commontree
WS, API = ROOT / "workspaces/labowner/work", ROOT / "api"
COMMON_IS_LATER = {
    "calibrate/position_calibration/clearance_retreat.py",          # a pointer to the one copy (tidy of 12-02)
    "microscope/microscope_free_space/model_scene.py",              # finds the hub and the scene code by itself (11-07)
    "microscope/microscope_free_space/object_pipeline.py",
    "microscope/microscope_free_space/test_model_scene.py",
    "move/reach-tool-angle/scripts/reviewed_trial.py",              # keeps the child's output when it fails (10-28)
    "move/reach-tool-angle/scripts/verify_rotation.py",             # the hub's executor, not the kit's
    "move/reach-tool-angle/references/continuous-rotation.md",
    "see/molmo_er_grasp/validate_pose.py",                          # the installed roll function first (12-02)
}
HUB_ABOVE = {       # file -> (in the workspace, in the common tree)
    "contact/contact_seek/test_stop_on_contact.py": ("parents[5]", "parents[3]"),
    "contact/contact_seek/test_six_axis_site_policy.py": ("parents[5]", "parents[3]"),
    "move/cartesian_path/test_full_rotation.py": ("parents[5]", "parents[3]"),
    "contact/contact_seek/test_contact_seek.py": ("HERE.parents[4]", "HERE.parents[2]"),
}
dry = "--dry" in sys.argv
common = commontree.common_units(ROOT)
mine, _ = commontree._workspace_units(WS, ROOT)
log = {"to_common": [], "to_workspace": [], "skipped_units": []}

def put(src: Path, dst: Path, rel: str, to_common: bool) -> None:
    if dry:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if rel in HUB_ABOVE:
        a, b = HUB_ABOVE[rel] if to_common else HUB_ABOVE[rel][::-1]
        text = src.read_text()
        assert text.count(a) == 1, (rel, a, text.count(a))
        dst.write_text(text.replace(a, b))
    else:
        shutil.copy2(src, dst)

for unit in sorted(set(mine) | set(common)):
    w, c = mine.get(unit, {}), common.get(unit, {})
    if unit not in mine or w == c:
        continue
    if not any(Path(p).suffix in commontree.CODE for p in w):
        log["skipped_units"].append(unit)                              # a run's records and nothing else
        continue
    for p in sorted(set(w) | set(c)):
        rel = f"{unit}/{p}"
        if p in w and (p not in c or (w[p] != c[p] and rel not in COMMON_IS_LATER)):
            put(WS / rel, API / rel, rel, True); log["to_common"].append(rel)
        elif p in c and (p not in w or w[p] != c[p]):
            put(API / rel, WS / rel, rel, False); log["to_workspace"].append(rel)
print({k: len(v) for k, v in log.items()}, "(dry run)" if dry else "")
print("to the workspace:", log["to_workspace"]); print("skipped:", log["skipped_units"])
if not dry:
    (ROOT / "state/tidy-20261202/levelled.json").write_text(json.dumps(log, indent=1))
