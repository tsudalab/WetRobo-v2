"""Where everything agents built and share lives: api/<area>/<unit>/.

Until 2026-12-01 these were spread over shared/skills, shared/experiments, methods, designs, tasks and proven —
folders named after how a thing had come in, not after what it does. The operator asked for one place, organised
by function: an *area* is a function of the bench (grasp, carry, cap, microscope, move, contact, see, calibrate,
models, system, parts); a *unit* is one capability, a folder holding whatever it has — SKILL.md (how an agent
uses it), scripts and their tests, METHOD.md / method.json (what was tried, with the verdict) and code/ (a
method record's snapshot of the code as it was). What a folder is, is told by the files in it, not by where it is.

    api/AREAS.json          the areas and what belongs in each
    api/tasks/              task definitions and, under proven/, the certified ones
    api/knowledge/          the lab's rules and findings

A member's workspace is a working copy of this tree (its root is api/): the same relative paths work in both.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = ROOT / "api"
NOT_AREAS = {"tasks", "knowledge"}
DEFAULT_AREA = "other"
# For a new unit whose author named no area: the first rule its name matches (the same rules that placed the
# 153 method records on 2026-12-01).
RULES = [
    ("models", r"molmo|spatiallm|decisions_api|vla\b"),
    ("system", r"transport|connection|public_stop|recorder|service|remote_control|diagnos"),
    ("calibrate", r"calibrat|image_motion"),
    ("microscope", r"microscope|stage_"),
    ("cap", r"cap_rotation|cap_turn|cap_loop|turn_cycle|turn_and|supported_turn"),
    ("contact", r"contact_seek|contact_search|contact_descent"),
    ("carry", r"transfer|carry|placement|release|righting|dispatcher|review_bridge|flask_cycles|regrasp"),
    ("move", r"tool_roll|roll|angle|angular|downward|_path|vertical|fixture|retreat|withdrawal|back_inside|"
             r"joint_bounds|jaw_relief|wrist|cartesian|level_closing"),
    ("see", r"snapshot|capture|triangulat|depth|rgbd|envelope|overlay|reconstruction|identity"),
    ("grasp", r"grasp|finger|close|alignment"),
]


def unit_module(unit: str, module: str, root: Path = API):
    """A module of a unit of the common tree (api/<area>/<unit>/<module>.py), for a hub tool that is only a window
    onto it: the capability stays a unit, credited and improvable like any other, and the tool calls the
    common tree's current version (reloaded when its file changes)."""
    import importlib.util
    import sys as _sys
    path = root / unit / f"{module}.py"
    if not path.is_file():
        raise FileNotFoundError(f"{path} is not in the common tree")
    key = f"api_unit_{unit.replace('/', '_').replace('-', '_')}_{module}"
    loaded = _sys.modules.get(key)
    if loaded is not None and getattr(loaded, "_loaded_mtime", None) == path.stat().st_mtime:
        return loaded
    spec = importlib.util.spec_from_file_location(key, path)
    mod = importlib.util.module_from_spec(spec)
    _sys.modules[key] = mod
    spec.loader.exec_module(mod)
    mod._loaded_mtime = path.stat().st_mtime
    return mod


def forward(name: str, unit: str, module: str, root: Path = API):
    """For a hub module that became a unit (a way of doing, seeing or checking: docs/OPERATIONS.md, "What goes in
    hub/"): `hub.<name>` becomes the unit's own module, the same object unit_module gives a hub tool, so an old
    `from hub import <name>` keeps working with its names, its state and what a test patches into it."""
    import sys as _sys
    mod = unit_module(unit, module, root)
    _sys.modules[name] = mod
    return mod


def areas(root: Path = API) -> dict[str, str]:
    """Area name -> what belongs there (api/AREAS.json), plus any area folder not listed yet."""
    try:
        listed = json.loads((root / "AREAS.json").read_text())
    except (OSError, ValueError):
        listed = {}
    if root.is_dir():
        for d in sorted(root.iterdir()):
            if d.is_dir() and d.name not in NOT_AREAS and not d.name.startswith((".", "_")):
                listed.setdefault(d.name, "")
    return listed


def unit_dirs(root: Path = API) -> list[Path]:
    """Every api/<area>/<unit>/ folder."""
    out = []
    for area in areas(root):
        folder = root / area
        if folder.is_dir():
            out += [d for d in sorted(folder.iterdir()) if d.is_dir() and not d.name.startswith((".", "_"))]
    return out


def find_unit(name: str, root: Path = API) -> Path | None:
    """The unit with this name, in whichever area it is (a skill's hyphens and a record's underscores are the same)."""
    for candidate in dict.fromkeys((name, name.replace("_", "-"), name.replace("-", "_"))):   # the exact name first
        for area in areas(root):
            if (root / area / candidate).is_dir():
                return root / area / candidate
    return None


def area_for(name: str) -> str:
    key = name.lower().replace("-", "_")
    for area, pattern in RULES:
        if re.search(pattern, key):
            return area
    return DEFAULT_AREA


def unit_dir(name: str, area: str | None = None, root: Path = API) -> Path:
    """Where this unit is, or where a new one goes: the named area, else the one its name suggests."""
    found = find_unit(name, root)
    if found:
        return found
    if area and area not in areas(root):
        raise ValueError(f"{area!r} is not one of the lab's areas ({', '.join(areas(root))}). Put it in the one "
                         f"it belongs to; if none covers this kind of work, open the area first with the hub "
                         f"tool new_area(name, what_belongs) and record again.")
    return root / (area or area_for(name)) / name


def skills(root: Path = API) -> list[Path]:
    """Every SKILL.md of a unit (not the copies inside a record's code/ snapshot)."""
    return sorted(root.glob("*/*/SKILL.md"))


def is_snapshot(path: Path, root: Path = API) -> bool:
    """A file inside a unit's code/ folder: a snapshot kept with a record, not the working code."""
    try:
        parts = path.resolve().relative_to(root.resolve()).parts
    except ValueError:
        return False
    return len(parts) > 3 and parts[2] == "code"


def common_path(path: str, root: Path = API) -> str:
    """A workspace path at its place in the common tree. A workspace of today is a working copy of api/, so
    its paths are already right (<area>/<unit>/...). One of the old layout says skills/<unit>/... or
    experiments/<unit>/...: that is the unit of that name, or a new one in the area its name suggests."""
    parts = Path(path).parts
    if len(parts) >= 2 and parts[0] in ("skills", "experiments"):
        unit = unit_dir(parts[1], root=root).relative_to(root)
        return str(unit / Path(*parts[2:])) if len(parts) > 2 else str(unit)
    return str(path)


BEFORE_LAYOUT = "f38f061b591f"       # the last commit with shared/skills, shared/experiments, methods (2026-12-01)
_OLD_BLOBS: dict[str, str] | None = None


def old_blob(kind_path: str) -> str | None:
    """The blob id a file had under shared/ before the re-layout ("skills/<u>/x.py" -> id), or None. A workspace
    made before then holds copies of those files at the same relative paths; one whose blob id still matches
    was never changed, and the common tree's rewritten copy stands for it."""
    global _OLD_BLOBS
    if _OLD_BLOBS is None:
        import subprocess
        _OLD_BLOBS = {}
        try:
            out = subprocess.run(["git", "-c", f"safe.directory={ROOT}", "ls-tree", "-r", BEFORE_LAYOUT, "--", "shared"],
                                 cwd=str(ROOT), capture_output=True, text=True, timeout=60).stdout
            for line in out.splitlines():
                meta, _, path = line.partition("\t")
                _OLD_BLOBS[path[len("shared/"):]] = meta.split()[2]
        except (OSError, subprocess.SubprocessError, IndexError):
            pass
    return _OLD_BLOBS.get(kind_path)


def blob_id(data: bytes) -> str:
    import hashlib
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()
