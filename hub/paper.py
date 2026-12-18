"""Writing a paper with the bench: a folder of your own for it, and a record of the units it builds on.

    python3 hub/paper.py start <name>                         # ~/papers/<name>/: private, never part of api/
    python3 hub/paper.py units <area/unit> ... [--claim "what you are writing"]   # run inside that folder
    python3 hub/paper.py check                                 # anything paper-like in your workspace's units?

Operator, firstbench, 2026-12-02: members should be able to write papers in whatever way suits them — options, not
rules — but a paper's documents must not end up in api/. So the line is drawn by kind:

  * what the robot can do (a capability someone else could call) is a unit in api/, shared and credited like
    any other, even when a paper is what it was built for;
  * the paper itself — its text, its figures and the scripts that draw them, the numbers pulled for it — lives in
    ~/papers/<name>/, outside the workspace: private to its author, never shared into api/, not in find_api, not
    reported as stray code, and the workspace's hooks and the Codex launcher leave it alone.

api/ refuses paper material on its own as well (is_paper_material: folders named paper, manuscript, thesis, ...,
and LaTeX, BibTeX, Word and slide files are never taken from a workspace into the common tree), and no area can
be named for it (hub/areas.py). docs/PAPERS.md lists the ways of writing that work well here.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

PAPER_FOLDERS = {"paper", "papers", "manuscript", "manuscripts", "thesis", "theses", "writeup", "write_up",
                 "write-up", "publication", "publications", "submission", "submissions", "rebuttal", "camera_ready",
                 "camera-ready", "overleaf"}
PAPER_SUFFIXES = {".tex", ".bib", ".bst", ".cls", ".sty", ".bbl", ".aux", ".docx", ".doc", ".pptx", ".ppt", ".key",
                  ".odt", ".pages"}
PAPER_NOTE = re.compile(r"^(paper|manuscript|thesis|draft)[^/]*\.md$", re.I)


def is_paper_material(path: str) -> bool:
    """A path (inside a unit, or a workspace) that belongs to a paper rather than to a capability."""
    parts = Path(path).parts
    if any(p.lower() in PAPER_FOLDERS for p in parts[:-1]):
        return True
    name = parts[-1] if parts else ""
    return Path(name).suffix.lower() in PAPER_SUFFIXES or bool(PAPER_NOTE.match(name))


def papers_home(home: Path | None = None) -> Path:
    return (home or Path.home()) / "papers"


def in_papers(path: Path, home: Path | None = None) -> bool:
    try:
        Path(path).resolve().relative_to(papers_home(home).resolve())
        return True
    except ValueError:
        return False


AGENT_NOTE = """# {name} — a paper

This folder is {who}'s paper. It is theirs: nothing here is shared into the lab's api/, found by find_api or
posted anywhere by the hub. Work here as they ask; these are the bench's conventions for a paper.

- **Call the bench, do not copy it.** Use the lab's units and the hub (`{root}`; `sys.path.insert(0, "{root}")`,
  then `from hub import ...`, or run a unit's script) instead of copying their code here. If the paper needs
  something new that the robot does, build it as a unit in the workspace (`{work}`), where it is shared and
  credited, and call it from here. What belongs here: the text, figures, the scripts that draw them, the numbers
  pulled for them.
- **Data with its source.** Copy what a figure needs into `data/` and say in `data/SOURCES.md` where each file
  came from (a run folder, a session, the archive: hub tools `archive_list` / `archive_fetch`). A figure's numbers
  come from `data/`, never typed in.
- **One script per figure** in `figures/`, writing the figure next to itself.
- **The units it builds on**: `python3 {root}/hub/paper.py units <area/unit> ...` records which units and which
  version of each the paper uses, and who built them (`units.json`), to cite them and to reproduce the work.
  `--claim "what this paper is"` tells the lab you are writing them up (shown in api/CREDITS.md and find_api;
  nothing is hidden or locked) — only when {who} says so.
- **Nothing about the paper in the lab's Slack channel** (the hub leaves such lines out anyway).
- The text is written where {who} chooses: a document tool (Claude Docs, Google Docs), Overleaf, or files here
  (this folder can be a git repository of its own: `git init`, or a clone of an Overleaf or GitHub project).
"""


def start(name: str, home: Path | None = None, member: str | None = None) -> dict:
    """~/papers/<name>/ with figures/, data/, notes for the author's agent (AGENTS.md, CLAUDE.md) and a README."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}", name):
        raise ValueError("a paper's folder name is one word: letters, digits, '.', '_' or '-'")
    folder = papers_home(home) / name
    created = not folder.exists()
    (folder / "figures").mkdir(parents=True, exist_ok=True)
    (folder / "data").mkdir(exist_ok=True)
    who = member or Path(home or Path.home()).name
    try:
        from hub import workspace
        work = workspace.workspace_dir(who)
    except Exception:                                    # noqa: BLE001 - no workspace of that name here
        work = "your workspace"
    note = AGENT_NOTE.format(name=name, who=who, root=ROOT, work=work)
    for fname in ("AGENTS.md", "CLAUDE.md"):
        path = folder / fname
        if not path.exists():
            path.write_text(note)
    sources = folder / "data" / "SOURCES.md"
    if not sources.exists():
        sources.write_text("# Where each data file came from\n\n| file | from | when |\n|---|---|---|\n")
    readme = folder / "README.md"
    if not readme.exists():
        readme.write_text(f"# {name}\n\nStarted {time.strftime('%Y-%m-%d')}. Where the text is written: \n")
    return {"folder": str(folder), "created": created,
            "next": "start your agent in this folder; record the units the paper builds on with "
                    f"`python3 {ROOT}/hub/paper.py units <area/unit> ...`"}


def _last_commit(unit: str) -> dict:
    out = subprocess.run(["git", "-c", f"safe.directory={ROOT}", "log", "-1", "--format=%H %ad", "--date=short", "--",
                          f"api/{unit}"], cwd=str(ROOT), capture_output=True, text=True).stdout.split()
    return {"commit": out[0], "date": out[1]} if len(out) == 2 else {}


def units(names: list[str], folder: Path | None = None, claim: str = "", member: str | None = None) -> dict:
    """Record in <folder>/units.json the version and the authors of each unit the paper builds on; claim them if
    asked. Returns the records and a sentence to credit the people."""
    from hub import apitree, credits
    folder = Path(folder or Path.cwd())
    path = folder / "units.json"
    try:
        kept = json.loads(path.read_text())
    except (OSError, ValueError):
        kept = {}
    out = {}
    for name in names:
        unit = name.strip("/").removeprefix("api/")
        if not (apitree.API / unit).is_dir():
            found = apitree.find_unit(unit.split("/")[-1])
            if found is None:
                out[unit] = {"error": "no such unit in api/"}
                continue
            unit = str(found.relative_to(apitree.API))
        c = credits.of(unit)
        people = [c["first"]["by"]] if c.get("first") else []
        people += [p for p in sorted(c.get("people") or {}, key=lambda n: -c["people"][n]) if p not in people]
        record = {"unit": unit, **_last_commit(unit), "built_by": people, "recorded": time.strftime("%Y-%m-%d")}
        if claim:
            try:
                credits.claim(unit, member or Path.home().name, claim)
                record["claimed_for"] = claim
            except Exception as exc:                     # noqa: BLE001
                record["claim_error"] = str(exc)[:160]
        kept[unit] = out[unit] = record
    path.write_text(json.dumps(kept, indent=1) + "\n")
    names_ = sorted({p for r in kept.values() for p in r.get("built_by", [])})
    credit = ("This work uses the WetRobo lab's shared units " + ", ".join(f"`{u}`" for u in sorted(kept))
              + (f", built by {', '.join(names_)}." if names_ else "."))
    return {"recorded_in": str(path), "units": out, "credit_sentence": credit}


def check(work: Path | None = None) -> dict:
    """Paper-like files in a workspace's units: they stay there (never shared), but belong in ~/papers."""
    from hub import workspace
    work = Path(work or workspace.workspace_dir(Path.home().name))
    found = []
    for p in work.rglob("*"):
        if p.is_file() and ".git" not in p.parts and is_paper_material(str(p.relative_to(work))):
            found.append(str(p.relative_to(work)))
    return {"workspace": str(work), "paper_material": sorted(found)[:200],
            "note": "none of these is shared into api/; move them to ~/papers/<name>/ (hub/paper.py start)" if found else "nothing"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("name")
    u = sub.add_parser("units")
    u.add_argument("units", nargs="+")
    u.add_argument("--claim", default="", help="say you are writing these up, and what for")
    u.add_argument("--folder", type=Path, default=None)
    sub.add_parser("check")
    args = parser.parse_args()
    if args.cmd == "start":
        out = start(args.name)
    elif args.cmd == "units":
        out = units(args.units, args.folder, args.claim)
    else:
        out = check()
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
