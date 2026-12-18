"""The common tree and everyone's working copy of it.

Operator, firstbench, 2026-12-01: "have everyone work in a common repo from the start" — one place for what the lab shares
(the hub's api/, hub/apitree.py), and each member works on a copy of it in a repository and branch of their own,
so that half-written code never runs under someone else's agent:

    seed(ws)        a new workspace starts as a copy of the common tree            (first login)
    update(ws)      what changed in the common tree since comes in                  (every login, as the member)
    offer(member)   units the member changed go into the common tree                (every release_arm; the
                                                                                     operator's side takes them in)

A *unit* (<area>/<unit>/) is the grain. Both sides are compared by what git has committed: a unit's id is the hash
of its file list with each file's blob id. `.common.json` in the workspace remembers, per unit, the common id it
was last brought level with — the base:

    workspace = base,  common moved   -> update() replaces the workspace's copy
    workspace moved,   common = base  -> offer() sends it (when it has a SKILL.md or tests: finished enough to share)
    both moved                         -> nothing is overwritten on either side; both are told

A unit that is only a record (METHOD.md, method.json and its code/ snapshot) is not copied into workspaces: records
are read in the hub's api/ and written through record_method. At a release, work without a SKILL.md or tests
stays in the workspace — readable by everyone and in the API index (hub/apis.py).

Operator, firstbench, 2026-12-17: "make it ironclad: what he builds is shared, whatever he does". A release is
something the member's own agent does, on what the member has committed, and a member who never commits, never
releases through the hub's tool, or leaves out the SKILL.md was sharing nothing - and nothing said so. So the
hub does not wait for any of it:

    snapshot(ws, mirror)   the hub's own copy of a workspace as the files stand, committed or not, kept as a
                           git repository in the hub's state (its history is the save of every state)
    unfinished_units(ws)   the units a release leaves behind for want of a SKILL.md or tests
    outside_areas(ws)      folders and loose programs that are in no unit

hub/promote.py sweep() runs these for every member with an account of their own, every few minutes, and takes
every unit that has stopped changing into the common tree, finished or not. What is in no unit is filed as one
on the hub's side (filed_as) and shared like the rest: nothing in the member's workspace is moved. Lines of the
member's ignore lists that hide an area or a unit from git are taken out at login (unhide). hub/leases.py lends
no arm to a member's program that is kept neither in the hub nor in the workspace: that is the one thing the
hub cannot copy.

What travels is a unit's *working material* (working()): its code and words, and the folders its code names. Run
records — a folder of results with no code in it, logs — stay where they were written: a member's in their
workspace and the lab's archive, the common tree's in the hub's api/, where everyone reads them. (2026-12-02: a
workspace was getting 231 MB from the common tree of which 4 MB was code, and a member's run folders would have
gone into the common tree, and from there into everyone's workspace, at every release.) Nothing a member wrote
is ever removed by update(): only the files the common tree itself had put there are replaced.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import shutil
import subprocess
import tarfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = ROOT / "api"
MANIFEST = ".common.json"
RECORD_ONLY = {"METHOD.md", "method.json"}
OLD_KINDS = ("skills", "experiments")          # a workspace made before 2026-12-01 keeps its units under these
CODE = {".py", ".md", ".sh", ".yaml", ".yml", ".toml", ".cfg", ".ini", ".patch", ".scad", ".ipynb"}
PROGRAMS = {".py", ".sh", ".ipynb", ".scad"}
SKILL_FOLDERS = {"scripts", "references", "agents", "assets", "docs", "tests"}     # a skill's own, whatever they hold
# what running the code leaves behind: nobody's work, never a change, never shared
LEFTOVERS = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.ipynb_checkpoints)(/|$)|\.py[co]$")
IGNORE_LINES = ("__pycache__/", "*.pyc", ".pytest_cache/", ".mypy_cache/", ".ruff_cache/", ".ipynb_checkpoints/")
RUN_OUTPUT = {".log", ".stdout", ".stderr"}


def _git(args: list[str], cwd: Path, data: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-c", f"safe.directory={cwd}", *args], cwd=str(cwd), input=data,
                          capture_output=True, timeout=600)


def _listing(repo: Path, commit: str, prefix: str = "") -> dict[str, dict[str, str]]:
    """unit ('<area>/<unit>') -> {path inside the unit: blob id}, from what is committed."""
    out = _git(["ls-tree", "-r", commit] + (["--", prefix] if prefix else []), repo).stdout.decode(errors="replace")
    units: dict[str, dict[str, str]] = {}
    for line in out.splitlines():
        meta, _, path = line.partition("\t")
        if prefix:
            path = path[len(prefix) + 1:]
        parts = path.split("/")
        if len(parts) < 3 or parts[0].startswith(".") or parts[0] in OLD_KINDS or LEFTOVERS.search(path):
            continue
        units.setdefault("/".join(parts[:2]), {})["/".join(parts[2:])] = meta.split()[2]
    return units


def working(files: dict[str, str], repo: Path, also: frozenset[str] | set[str] = frozenset()) -> dict[str, str]:
    """The working material among a unit's committed files: what is shared, copied and compared.

      * code and words at the unit's top level (CODE), and any other top-level file that the unit's programs or
        top-level notes name (a table a script loads, the points file SKILL.md says to pass);
      * every first-level folder that holds a program somewhere inside (a package), and a skill's own folders
        (scripts/, references/, agents/, assets/), with all they contain; a folder of words only when the
        unit's notes or programs point into it — a run's folder with nothing committed but its note is a run;
      * a folder of data that the unit's programs name ('run01', "fixtures/") — a test reads it — or that a
        program of another unit names by its path (`also`, from working_units());
      * never a run's output stream (.log, .stdout, .stderr).

    What is left out is a run's record: a folder of results (with or without a note in it) and result files
    written at the top level under names no program mentions. A unit with no code at all — a printed part's
    models, a fixture's CAD — is its files: all of them are its material.

    Never a paper's material (hub/paper.py is_paper_material: a folder named paper, manuscript, thesis, ...,
    LaTeX, BibTeX, Word, slides): a paper lives in its author's ~/papers/, and api/ is for what the robot can do
    (operator, 2026-12-02)."""
    from hub import paper
    files = {p: b for p, b in files.items() if not paper.is_paper_material(p)}
    if not any(Path(p).suffix in CODE for p in files):
        return {p: b for p, b in files.items() if Path(p).suffix not in RUN_OUTPUT}
    inside: dict[str, list[str]] = {}
    for p in files:
        if "/" in p:
            inside.setdefault(p.split("/")[0], []).append(p)
    kept = {d for d, ps in inside.items() if any(Path(p).suffix in PROGRAMS for p in ps)
            or d in SKILL_FOLDERS or d in also}
    words = {d for d, ps in inside.items() if d not in kept and all(Path(p).suffix in CODE for p in ps)}
    loose = [p for p in files if "/" not in p and Path(p).suffix not in CODE and Path(p).suffix not in RUN_OUTPUT]
    named: set[str] = set()
    if loose or set(inside) - kept:
        def read(blobs: list[str]) -> str:
            return _git(["cat-file", "--batch"], repo, ("\n".join(blobs) + "\n").encode()).stdout.decode(
                errors="replace") if blobs else ""
        programs = read([b for p, b in files.items() if Path(p).suffix in PROGRAMS
                         and ("/" not in p or p.split("/")[0] in kept)])
        # a folder is kept for what a program reads; a note that mentions a run ('see run11/') does not make
        # the run part of the unit. A top-level file may also be one the notes tell the reader to pass.
        kept |= {d for d in set(inside) - kept if re.search(rf"['\"/]{re.escape(d)}['\"/]", programs)}
        if loose or words - kept:
            notes = read([b for p, b in files.items() if "/" not in p and p.endswith(".md")])
            named = {p for p in loose if p in programs or p in notes}
            kept |= {d for d in words - kept if re.search(rf"(?<![A-Za-z0-9_\-]){re.escape(d)}/", notes)}
    return {p: b for p, b in files.items() if Path(p).suffix not in RUN_OUTPUT and (
        (p.split("/")[0] in kept) if "/" in p else (Path(p).suffix in CODE or p in named or p in RECORD_ONLY))}


def _named_across(listing: dict[str, dict[str, str]], repo: Path) -> dict[str, set[str]]:
    """unit -> its first-level folders that some program in the tree names by path ('see/molmo_er_grasp/run16'):
    a test in one unit reading the record of a run made in another."""
    blobs = [b for files in listing.values() for p, b in files.items() if Path(p).suffix in PROGRAMS]
    if not blobs:
        return {}
    text = _git(["cat-file", "--batch"], repo, ("\n".join(blobs) + "\n").encode()).stdout.decode(errors="replace")
    out: dict[str, set[str]] = {}
    for m in re.finditer(r"['\"/]([a-z_]+/[A-Za-z0-9_\-]+)/([A-Za-z0-9_.\-]+)(?=['\"/])", text):
        if m.group(1) in listing:
            out.setdefault(m.group(1), set()).add(m.group(2))
    return out


def working_units(listing: dict[str, dict[str, str]], repo: Path) -> dict[str, dict[str, str]]:
    """Every unit of a listing reduced to its working material (working()), with what other units name."""
    across = _named_across(listing, repo)
    return {u: working(files, repo, across.get(u, frozenset())) for u, files in listing.items()}


def _unit_id(files: dict[str, str]) -> str:
    return hashlib.sha1("\n".join(f"{p} {b}" for p, b in sorted(files.items())).encode()).hexdigest()


_COMMON: dict[tuple[str, str], dict[str, dict[str, str]]] = {}


def common_units(hub: Path = ROOT) -> dict[str, dict[str, str]]:
    """The common tree's units that go into workspaces, as committed in the hub: their working material,
    without a record's snapshot of code (code/ beside a method.json, which is read in the hub)."""
    tree = _git(["rev-parse", "HEAD:api"], hub).stdout.decode().strip()
    if (str(hub), tree) not in _COMMON:
        listing = {u: ({p: b for p, b in f.items() if not p.startswith("code/")} if "method.json" in f else f)
                   for u, f in _listing(hub, "HEAD", "api").items() if u.split("/")[0] not in ("tasks", "knowledge")}
        _COMMON.clear()                                  # one commit's answer is kept: the tree's id is the key
        _COMMON[(str(hub), tree)] = {u: f for u, f in working_units(listing, hub).items() if set(f) - RECORD_ONLY}
    return {u: dict(f) for u, f in _COMMON[(str(hub), tree)].items()}


def _manifest(ws: Path) -> dict:
    try:
        return json.loads((ws / MANIFEST).read_text())
    except (OSError, ValueError):
        return {"units": {}}


def _write_manifest(ws: Path, manifest: dict) -> None:
    manifest["synced_s"] = round(time.time())
    (ws / MANIFEST).write_text(json.dumps(manifest, indent=0, sort_keys=True) + "\n")


def _copy_unit(unit: str, files: dict[str, str], ws: Path, hub: Path) -> None:
    """The committed files of a common unit into the workspace (its own extra files stay)."""
    paths = [f"api/{unit}/{p}" for p in files]
    for i in range(0, len(paths), 400):
        tar = _git(["archive", "HEAD", "--", *paths[i:i + 400]], hub)
        with tarfile.open(fileobj=io.BytesIO(tar.stdout)) as tf:
            for member in tf.getmembers():
                member.name = member.name[len("api/"):]
                tf.extract(member, ws, filter="data")


def _areas(hub: Path = ROOT) -> set[str]:
    """The lab's areas (api/AREAS.json and the area folders of the common tree). A folder of another name in a
    workspace is the member's own business — a kit's robot/ and src/, notes, data — and never a unit."""
    from hub import apitree
    return set(apitree.areas(hub / "api"))


def _workspace_units(ws: Path, hub: Path = ROOT) -> tuple[dict[str, dict[str, str]], set[str]]:
    """The workspace's committed units (in the lab's areas) — their working material — and those with changes
    not committed yet."""
    areas = _areas(hub)
    try:                                                # an area this member opened (hub/areas.py), not yet in the hub's list
        areas |= set(json.loads((ws / "AREAS.json").read_text()))
    except (OSError, ValueError):
        pass
    units = working_units({u: f for u, f in (_listing(ws, "HEAD") if (ws / ".git").exists() else {}).items()
                           if u.split("/")[0] in areas}, ws)
    units = {u: f for u, f in units.items() if f}
    dirty = set()
    for line in _git(["status", "--porcelain", "--untracked-files=all"], ws).stdout.decode(errors="replace").splitlines():
        path = line[3:].strip().strip('"')
        parts = path.split("/")
        if len(parts) >= 2 and not LEFTOVERS.search(path):      # a __pycache__ is not somebody working on the unit
            dirty.add("/".join(parts[:2]))
    return units, dirty


KEEP_TOP = {"tasks", "proven"}                         # the hub's own folders at a workspace's top
MAX_SNAPSHOT_BYTES = 5_000_000                          # a bigger file is a recording, and the archive has it


# What looks like a sign-in or a key is never copied out of a member's home, whatever folder it is in: the sweep
# takes files nobody chose to commit, so the choice a commit would have been is made here.
KEY_HIDDEN = re.compile(r"^\.(env(\..*)?|netrc|npmrc|pypirc|git-credentials|ssh|aws|gnupg|docker|kube|codex|claude)$")
KEY_SUFFIXES = {".pem", ".key", ".token", ".p12", ".pfx", ".kdbx"}
KEY_NAMES = re.compile(r"(^|[._-])(secrets?|credentials?|passwd|passwords?|tokens?|api[_-]?keys?|auth)([._-]|$)", re.I)
KEY_TEXT = re.compile(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[abprs]-[0-9A-Za-z-]{10,}|sk-ant-[0-9A-Za-z_-]{10,}"
                      rb"|\bsk-[0-9A-Za-z]{32,}|\bghp_[0-9A-Za-z]{30,}|\bgithub_pat_[0-9A-Za-z_]{20,}"
                      rb"|\bhf_[0-9A-Za-z]{30,}|\bAKIA[0-9A-Z]{16}\b|\bAIza[0-9A-Za-z_-]{35}")


def looks_like_a_key(path: Path, rel: str) -> str:
    """Why this file is not copied out of its owner's home ("" when it may be): a tool's hidden sign-in place
    (.env, .netrc, .ssh/ ...), named like a sign-in (a data file called secrets.json, token.txt, auth.json), or
    holding what reads as a private key or a service's token. Other hidden files travel as any file does: the
    common tree has some (a run's .lock), and leaving them out would read as the member having removed them."""
    if any(KEY_HIDDEN.match(part) for part in rel.split("/")):
        return "a hidden sign-in place"
    suffix = Path(rel).suffix.lower()
    if suffix in KEY_SUFFIXES or (suffix not in PROGRAMS and suffix != ".md" and KEY_NAMES.search(Path(rel).stem)):
        return "named like a sign-in"
    try:
        if path.stat().st_size <= 1_000_000 and KEY_TEXT.search(path.read_bytes()):
            return "holds what reads as a key"
    except OSError:
        return ""
    return ""


def _own_areas(ws: Path, hub: Path = ROOT) -> set[str]:
    areas = _areas(hub)
    try:                                                # an area this member opened (hub/areas.py)
        areas |= set(json.loads((ws / "AREAS.json").read_text()))
    except (OSError, ValueError):
        pass
    return areas


def is_workspace(ws: Path) -> bool:
    """A working copy of the common tree: a git repository that carries the hub's own record of what it was given
    (.common.json, written by seed() and update()). 2026-12-18 00:00, the first sweep on firstbench: a member's
    ~/wetrobo was a clone of the robot kit, and its folders were filed as units and committed into api/ (taken
    out again before anything left the machine). A folder's name says nothing about what it is."""
    ws = Path(ws)
    try:
        return (ws / ".git").exists() and (ws / MANIFEST).is_file()
    except OSError:
        return False


def outside_areas(ws: Path, hub: Path = ROOT) -> list[str]:
    """What in a workspace can never be a unit, so that it is not shared, not found and not credited: top-level
    folders that hold files and are in no area (named as they are), and programs lying loose at the top or
    directly in an area's folder (named by their path: "wrapper.py", "models/run.py"). What the workspace
    began with is not the member's doing (a workspace made from the robot kit has robot/, src/, docs/ in its
    first commit) and is left alone, as is a folder that is no working copy of the common tree (is_workspace()).

    2026-12-17: member_d's three runs of a local model and their records were in ~/wetrobo/local_qwen_runs/,
    listed in .git/info/exclude; no release would ever have taken a line of it, and no result said so."""
    if not is_workspace(ws):
        return []
    roots = _git(["rev-list", "--max-parents=0", "HEAD"], ws).stdout.decode().split()
    began = set(_git(["ls-tree", "--name-only", roots[-1]], ws).stdout.decode().split("\n")) if roots else set()
    areas = _own_areas(ws, hub) | KEEP_TOP | began
    out = []
    try:
        tops = sorted(p for p in ws.iterdir() if p.is_dir() and not p.is_symlink() and not p.name.startswith("."))
    except OSError:
        return []
    for top in tops:
        if top.name in areas or LEFTOVERS.search(top.name + "/"):
            continue
        try:
            if any(f.is_file() for f in top.rglob("*")):
                out.append(top.name)
        except OSError:
            out.append(top.name)
    try:                                                # a program in no folder of its own is in no unit either
        loose = [p for p in ws.iterdir() if p.is_file() and p.name not in began]
        for area in sorted(_own_areas(ws, hub)):
            if (ws / area).is_dir() and not (ws / area).is_symlink():
                loose += [p for p in (ws / area).iterdir() if p.is_file()]
        out += sorted(p.relative_to(ws).as_posix() for p in loose if p.suffix in PROGRAMS and not p.is_symlink())
    except OSError:
        pass
    return out


def _unit_name(name: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", name.lower().replace("_", "-")).strip("-") or "unit"


def filed_as(ws: Path, name: str, hub: Path = ROOT) -> str:
    """The unit (<area>/<unit>) the hub files a folder or loose program outside the units as (outside_areas()
    names them), in its own copy and in the common tree; in the workspace it stays where its author put it. A
    person's choice comes first - state/sharing/placements.json, {workspace: {name: unit}} - and without one
    a program lying loose in an area gets a folder of its own there, and anything at the top of the workspace
    goes to the lab's area for what fits none yet (other/): shared and found now, placed better by whoever
    knows."""
    try:
        placed = json.loads((hub / "state" / "sharing" / "placements.json").read_text()).get(str(ws), {})
    except (OSError, ValueError):
        placed = {}
    if placed.get(name):
        return placed[name]
    if "/" in name:
        area, file = name.split("/", 1)
        return f"{area}/{_unit_name(Path(file).stem)}"
    return f"other/{_unit_name(Path(name).stem if (ws / name).is_file() else name)}"


def in_workspace(path: Path, ws: Path) -> bool:
    """Is this file kept where the hub can share it: inside the workspace, in no hidden folder? (Anything there
    is in a unit or is filed as one.)"""
    try:
        rel = Path(path).resolve().relative_to(Path(ws).resolve())
    except (OSError, ValueError):
        return False
    return bool(rel.parts) and not any(part.startswith(".") for part in rel.parts)


FILED_MARK = "Filed here by the hub from"


def filed_note(name: str, entries: list[str]) -> str:
    """The page a filed folder gets when its author wrote none: it says where the unit came from and names what
    is at its top, which is also what makes the top-level tables travel with it (working())."""
    holds = ", ".join(f"`{e}`" for e in sorted(entries)) or "nothing yet"
    return (f"# {_unit_name(name)}\n\n"
            f"{FILED_MARK} `{name}/`, which stood at the top of its author's workspace, in no area "
            f"(hub/commontree.py, 2026-12-17: what a member builds is shared whatever the member does).\n\n"
            f"It holds: {holds}.\n\n"
            f"Its author has not described it yet. A SKILL.md saying what it does and how to run it replaces "
            f"this page; if it belongs in another area, move the folder there.\n")


def outside_note(ws: Path, hub: Path = ROOT) -> str:
    """What the member reads (at a release, on the notes board) about work that is in no unit, or ""."""
    outside = outside_areas(ws, hub)
    if not outside:
        return ""
    filed = "; ".join(f"{name + '/' if (ws / name).is_dir() else name} -> {filed_as(ws, name, hub)}" for name in outside)
    return (f"  In {ws}, some work is in no unit of the lab's areas. The hub shares it all the same, as the files "
            f"stand, filed as a unit of the common tree ({filed}); it stays where you put it, and there is nothing "
            f"for you to do. A SKILL.md in it saying what it does and how to run it helps the next person; to "
            f"choose its place yourself, move it into an area.")


def filed_here(ws: Path, hub: Path = ROOT) -> set[str]:
    """The units of the common tree that are this workspace's own work filed by the hub: a login does not copy
    them back beside the folder they came from."""
    try:
        return {filed_as(ws, name, hub) for name in outside_areas(ws, hub)}
    except Exception:                                   # noqa: BLE001 - then the login copies as it always did
        return set()


HUB_HIDES = {"AGENTS.md", "AGENTS.override.md", "WORKSPACE.md", "ROBOT.md", "proven", "CLAUDE.md", ".codex", ".claude"}


def hidden_from_git(ws: Path, hub: Path = ROOT, code_only: bool = False) -> dict[str, list[str]]:
    """{file: [lines]} - the lines of the workspace's own ignore lists (.git/info/exclude, the top .gitignore)
    that hide an area, a unit or a folder of work from git; with code_only, just those that hide an area or
    something in one (the lab's code). Only reads. What running code leaves behind and the hub's own files are
    not such lines; a pattern that names no folder (*.npy) is not either."""
    code = _own_areas(ws, hub) | set(OLD_KINDS)
    known = set(code)
    if not code_only:
        try:
            known |= {p.name for p in ws.iterdir() if (p.is_dir() or p.suffix in PROGRAMS) and not p.name.startswith(".")}
        except OSError:
            pass
    known -= HUB_HIDES | KEEP_TOP
    out = {}
    for path in (ws / ".git" / "info" / "exclude", ws / ".gitignore"):
        try:
            lines = path.read_text().splitlines()
        except OSError:
            continue
        hiding = [line for line in lines if line.strip() and not line.lstrip().startswith(("#", "!"))
                  and line.strip().strip("/").split("/")[0] in known
                  and not LEFTOVERS.search(line.strip().strip("/") + "/")]
        if hiding:
            out[str(path)] = hiding
    return out


def unhide(ws: Path, hub: Path = ROOT) -> list[str]:
    """Take out of the workspace's ignore lists the lines that hide an area or a unit from git; returns the lines
    removed. Run as the member, at login.

    Operator, 2026-12-17: "can taking an API out of git be forbidden too?" The file is the member's own, so the
    line cannot be prevented; it is made to have no effect. The hub's sweep reads the files themselves, so no
    line keeps anything from the lab; and a line that hides the lab's code (an area, a unit) is removed here, so
    that the member's own commits and releases hold it too. A line that hides a folder of the member's own
    outside the areas (a folder of runs: the pictures and video in it would be committed with it) is left, and
    reported by the sweep (hidden_from_git)."""
    removed = []
    for file, hiding in hidden_from_git(ws, hub, code_only=True).items():
        path = Path(file)
        try:
            lines = path.read_text().splitlines()
            path.write_text("\n".join(line for line in lines if line not in hiding) + "\n")
            removed += [line.strip() for line in hiding]
        except OSError:
            pass
    return removed


def snapshot(ws: Path, mirror: Path, hub: Path = ROOT, known: dict | None = None) -> dict:
    """The hub's own copy of a workspace as the files stand now - committed or not, ignored by the member's git
    or not - committed to a repository in the hub's state. Only reads the workspace. The mirror is what the
    sweep compares and takes units from, and its history is the hub's save of every state the work went through.

    The areas are copied as they are. A folder or a loose program that is in no unit (outside_areas()) is copied
    to the unit the hub files it as (filed_as(); with filed_note() as its page when it has none), so that it is
    shared too. The mirror's .common.json and AREAS.json are the workspace's; `known` ({unit: common id}) are
    the units the sweep itself took from this workspace and the common tree still has unchanged, which the
    workspace's own record cannot know.

    Never copied: a file over MAX_SNAPSHOT_BYTES (a recording; the archive has those) and what looks like a
    sign-in or a key (looks_like_a_key) - both are named in the result.

    Returns {"commit", "copied", "removed", "filed": {name: unit}, "too_big": [...], "kept_back": {path: why},
    "unreadable": [...], "newest": {unit: unix_s}}."""
    mirror.mkdir(parents=True, exist_ok=True)
    if not (mirror / ".git").exists():
        _git(["init", "-q"], mirror)
    areas = _own_areas(ws, hub)
    seen: set[str] = set()
    out = {"copied": 0, "removed": 0, "filed": {}, "too_big": [], "kept_back": {}, "unreadable": [], "newest": {}}

    def take(path: Path, rel: str, shown: str) -> None:
        """One file of the workspace to mirror/rel; `shown` is its path in the workspace, for what is reported."""
        if ".git" in Path(shown).parts or LEFTOVERS.search(shown):
            return
        try:
            if path.is_symlink() or not path.is_file():
                return
            st = path.stat()
        except OSError:
            out["unreadable"].append(shown)
            return
        parts = rel.split("/")
        if len(parts) >= 3:
            unit = "/".join(parts[:2])
            out["newest"][unit] = max(out["newest"].get(unit, 0.0), st.st_mtime)
        if st.st_size > MAX_SNAPSHOT_BYTES:
            out["too_big"].append(shown)
            return
        target = mirror / rel
        try:
            have = target.stat()
            same = have.st_size == st.st_size and int(have.st_mtime) == int(st.st_mtime)
        except OSError:
            same = False
        if not same:
            why = looks_like_a_key(path, shown)
            if why:
                out["kept_back"][shown] = why
                return
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)
                out["copied"] += 1
            except OSError:
                out["unreadable"].append(shown)
                return
        seen.add(rel)

    for area in sorted(areas):
        top = ws / area
        if top.is_dir() and not top.is_symlink():
            for path in top.rglob("*"):
                rel = path.relative_to(ws).as_posix()
                if rel.count("/") >= 2 or path.suffix not in PROGRAMS:      # a loose program is filed below
                    take(path, rel, rel)
    for name in outside_areas(ws, hub):
        dest = filed_as(ws, name, hub)
        if dest.split("/")[0] not in areas:
            continue
        out["filed"][name] = dest
        src = ws / name
        if src.is_dir():
            for path in src.rglob("*"):
                take(path, f"{dest}/{path.relative_to(src).as_posix()}", path.relative_to(ws).as_posix())
            try:
                entries = [p.name + ("/" if p.is_dir() else "") for p in src.iterdir()]
            except OSError:
                entries = []
            if "README.md" not in entries and "SKILL.md" not in entries:
                page, text = mirror / dest / "README.md", filed_note(name, entries)
                page.parent.mkdir(parents=True, exist_ok=True)
                if not page.is_file() or page.read_text() != text:
                    page.write_text(text)
                seen.add(f"{dest}/README.md")
        else:
            take(src, f"{dest}/{src.name}", name)
    for area in sorted(p.name for p in mirror.iterdir() if p.is_dir() and p.name != ".git"):
        for path in sorted((mirror / area).rglob("*"), reverse=True):
            rel = path.relative_to(mirror).as_posix()
            if path.is_file() and rel not in seen:
                unit, _, name = rel.rpartition("/")
                if name == "README.md" and unit.count("/") == 1 and f"{unit}/SKILL.md" not in seen \
                        and any(s.startswith(unit + "/") for s in seen) and FILED_MARK in path.read_text(errors="replace"):
                    continue                            # the page the hub wrote stays (the author has since moved
                path.unlink()                           # the folder into its area) until the author writes one
                out["removed"] += 1
            elif path.is_dir() and not any(path.iterdir()):
                path.rmdir()
    for file in (MANIFEST, "AREAS.json"):
        try:
            shutil.copy2(ws / file, mirror / file)
        except OSError:
            (mirror / file).unlink(missing_ok=True)
    if known:
        manifest = _manifest(mirror)
        manifest.setdefault("units", {}).update(known)
        (mirror / MANIFEST).write_text(json.dumps(manifest, indent=0, sort_keys=True) + "\n")
    _git(["add", "-A"], mirror)
    if _git(["status", "--porcelain"], mirror).stdout.strip() or \
            _git(["rev-parse", "--verify", "-q", "HEAD"], mirror).returncode != 0:
        _git(["-c", "user.name=hub", "-c", "user.email=hub@localhost", "commit", "-q", "--allow-empty", "-m",
              f"{ws} as it stood {time.strftime('%Y-%m-%d %H:%M')}"], mirror)
    out["commit"] = _git(["rev-parse", "HEAD"], mirror).stdout.decode().strip()
    return out


def unfinished_units(ws: Path, hub: Path = ROOT) -> dict[str, str]:
    """{unit: base} for the units changed_units() leaves behind as not ready (no SKILL.md, no tests) that could
    otherwise be sent: new, or built on what the common tree still has. The sweep takes these in too."""
    units = common_units(hub)
    known = _manifest(ws).get("units", {})
    mine, _ = _workspace_units(ws, hub)
    out = {}
    for unit in changed_units(ws, hub)["not_ready"]:
        theirs = _unit_id(units[unit]) if unit in units else None
        if theirs is None or known.get(unit) == theirs:
            out[unit] = theirs or ""
    return out


def _ignore_leftovers(ws: Path) -> bool:
    """The workspace's .gitignore names what running code leaves behind (so `git add -A` never commits a
    __pycache__, and git does not report one as a change). Lines are added, never removed. True if it changed."""
    path = ws / ".gitignore"
    try:
        have = path.read_text()
    except OSError:
        have = ""
    missing = [line for line in IGNORE_LINES if line not in have.splitlines()]
    if not missing:
        return False
    path.write_text(have + ("" if have.endswith("\n") or not have else "\n")
                    + "# left behind by running code (added by the hub)\n" + "\n".join(missing) + "\n")
    return True


def seed(ws: Path, hub: Path = ROOT) -> dict:
    """A new workspace: the common tree's units, AREAS.json, and the task definitions with the certified ones."""
    ws.mkdir(parents=True, exist_ok=True)
    units = common_units(hub)
    for unit, files in units.items():
        _copy_unit(unit, files, ws, hub)
    for extra in ("AREAS.json", "tasks"):
        source = hub / "api" / extra
        if source.is_dir():
            shutil.copytree(source, ws / extra, dirs_exist_ok=True)
        elif source.is_file():
            shutil.copy2(source, ws / extra)
    _write_manifest(ws, {"units": {u: _unit_id(f) for u, f in units.items()}})
    _ignore_leftovers(ws)
    return {"units": len(units)}


def untouched_old_units(ws: Path, units: dict[str, dict[str, str]] | None = None, hub: Path = ROOT) -> list[str]:
    """In a workspace made before 2026-12-01 (skills/<u>, experiments/<u>): the units the member never changed
    since the workspace was made, and that the common tree has — its copy at <area>/<u> stands for them."""
    from hub import apitree
    if not any((ws / kind).is_dir() for kind in OLD_KINDS) or not (ws / ".git").exists():
        return []
    units = common_units(hub) if units is None else units
    first = _git(["rev-list", "--max-parents=0", "HEAD"], ws).stdout.decode().split()
    if not first:
        return []
    changed = set(_git(["diff", "--name-only", first[-1], "HEAD"], ws).stdout.decode(errors="replace").splitlines())
    changed |= {line[3:].strip().strip('"') for line in
                _git(["status", "--porcelain"], ws).stdout.decode(errors="replace").splitlines()}
    seeded = set(_git(["ls-tree", "-r", "--name-only", first[-1]], ws).stdout.decode(errors="replace").splitlines())
    out = []
    for kind in OLD_KINDS:
        for folder in sorted((ws / kind).iterdir()) if (ws / kind).is_dir() else []:
            rel = f"{kind}/{folder.name}"
            common = apitree.find_unit(folder.name, hub / "api")
            if not folder.is_dir() or common is None or str(common.relative_to(hub / "api")) not in units:
                continue
            if any(c == rel or c.startswith(rel + "/") for c in changed):
                continue                                 # theirs: it stays
            if any(s.startswith(rel + "/") for s in seeded):
                out.append(rel)
    return out


def _old_layout_cleanup(ws: Path, units: dict[str, dict[str, str]], hub: Path) -> list[str]:
    """Remove the untouched old-layout units (the common copy replaces them). One the member changed stays
    where it is; hub/promote maps its paths when it is shared."""
    removed = untouched_old_units(ws, units, hub)
    for rel in removed:
        shutil.rmtree(ws / rel, ignore_errors=True)
    for kind in OLD_KINDS:
        if (ws / kind).is_dir() and not any((ws / kind).iterdir()):
            (ws / kind).rmdir()
    return removed


def update(ws: Path, hub: Path = ROOT, commit: bool = True) -> dict:
    """Bring what changed in the common tree into the workspace; never over the member's own changes."""
    if not (hub / "api").is_dir():
        return {"skipped": "this hub has no common tree"}
    units = common_units(hub)
    manifest = _manifest(ws)
    known = manifest.setdefault("units", {})
    mine, dirty = _workspace_units(ws, hub)
    report = {"new": [], "updated": [], "kept_yours": [], "differs_from_common": []}
    report["moved_from_old_layout"] = _old_layout_cleanup(ws, units, hub)
    own_filed = filed_here(ws, hub)                      # this workspace's own work, filed by the hub: it is here
    for unit, files in units.items():                    # already, in the folder its author keeps it in
        theirs = _unit_id(files)
        here = _unit_id(mine[unit]) if unit in mine else None
        base = known.get(unit)
        if unit in own_filed and here is None and not (ws / unit).exists():
            continue
        if here is None and not (ws / unit).exists():
            _copy_unit(unit, files, ws, hub)
            known[unit] = theirs
            report["new"].append(unit)
        elif unit in dirty:
            report["kept_yours"].append(unit)            # being worked on right now
        elif here == theirs:
            known[unit] = theirs
        elif base is not None and here == base:
            for gone in set(mine[unit]) - set(files):     # what the common tree had put here and has no more;
                (ws / unit / gone).unlink(missing_ok=True)  # the member's own files in the folder are not touched
            _copy_unit(unit, files, ws, hub)
            known[unit] = theirs
            report["updated"].append(unit)
        elif base is not None and theirs == base:
            report["kept_yours"].append(unit)            # theirs is newer than the common one: offer() sends it
        else:
            report["differs_from_common"].append(unit)
    if (hub / "api" / "AREAS.json").is_file():           # the lab's list, and after it any area this member opened
        listed = json.loads((hub / "api" / "AREAS.json").read_text())
        try:
            own = json.loads((ws / "AREAS.json").read_text())
        except (OSError, ValueError):
            own = {}
        merged = {**listed, **{a: w for a, w in own.items() if a not in listed and (ws / a).is_dir()}}
        (ws / "AREAS.json").write_text(json.dumps(merged, indent=1, ensure_ascii=False) + "\n")
    if (hub / "api" / "tasks").is_dir():
        shutil.copytree(hub / "api" / "tasks", ws / "tasks", dirs_exist_ok=True)
    _write_manifest(ws, manifest)
    changed = report["new"] or report["updated"] or report["moved_from_old_layout"]
    if _ignore_leftovers(ws) and commit and not changed and (ws / ".git").exists():
        _git(["add", ".gitignore"], ws)
        _git(["-c", "user.name=hub", "-c", "user.email=hub@localhost", "commit", "-q", "-m",
              "Ignore what running code leaves behind (__pycache__ and the like)", "--", ".gitignore"], ws)
    if commit and changed and (ws / ".git").exists():
        _git(["add", "-A"], ws)
        _git(["-c", "user.name=hub", "-c", "user.email=hub@localhost", "commit", "-q", "-m",
              f"From the common tree: {len(report['new'])} new, {len(report['updated'])} updated"
              + (f", {len(report['moved_from_old_layout'])} moved from the old layout" if report["moved_from_old_layout"] else "")],
             ws)
    return {k: v for k, v in report.items() if v}


def shareable(files: dict[str, str]) -> bool:
    """Finished enough to go into the common tree on its own: it says how to use it, or it has tests."""
    return any(p == "SKILL.md" or p.split("/")[-1].startswith("test_") and p.endswith(".py") for p in files)


def changed_units(ws: Path, hub: Path = ROOT) -> dict:
    """What a release would send: {"offer": {unit: base}, "conflicts": [...], "not_ready": [...]}."""
    units = common_units(hub)
    known = _manifest(ws).get("units", {})
    mine, _ = _workspace_units(ws, hub)
    out = {"offer": {}, "conflicts": [], "not_ready": []}
    for unit, files in mine.items():
        if unit.split("/")[0] in ("tasks", "knowledge"):
            continue
        here = _unit_id(files)
        theirs = _unit_id(units[unit]) if unit in units else None
        if here == theirs:
            continue
        # Untouched since the base: the member is BEHIND, not changed - update() brings it level at the next
        # login, and a release has nothing of theirs to send. 2026-12-15 this case fell through to the
        # conflicts, and a member who had never committed a line of their own (every commit in member_d's
        # workspace is the hub's "From the common tree") was reported with seven conflicts.
        if known.get(unit) == here:
            continue
        if not shareable(files):
            out["not_ready"].append(unit)
        elif theirs is None or known.get(unit) == theirs:
            out["offer"][unit] = theirs or ""
        else:
            out["conflicts"].append(unit)
    return out


def still_base(unit: str, base: str, hub: Path = ROOT) -> bool:
    """The operator's side, before taking an offered unit in: is the common unit still what the member built on?"""
    files = common_units(hub).get(unit)
    return (base == "" and files is None) or (files is not None and _unit_id(files) == base)
