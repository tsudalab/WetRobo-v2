"""Code a member keeps where the lab does not see it.

Operator, firstbench, 2026-12-02: everything written in a workspace is shared with the lab and credited to its
author (hub/commontree.py, hub/credits.py). Code written anywhere else — a folder of one's own in the home — is
neither: nobody finds it, and it is the same loss as writing it twice. The agent's hook already sends new files
to the workspace (hub/dup_hook.py placement); this is the look afterwards, for what got there another way.

    python3 hub/strays.py              # every member (as the operator: what their homes let the lab's group read)
    python3 hub/strays.py --member hu

A member sees their own list when they log in (hub/join.py), with where to move it. Nothing is moved, removed or
refused here.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CODE = {".py", ".ipynb", ".sh", ".js", ".ts", ".c", ".cc", ".cpp", ".h", ".hpp", ".rs", ".go", ".jl", ".m", ".r"}
# what tools put in a home: not somebody's code
TOOL_DIRS = {".cache", ".local", ".config", ".codex", ".claude", ".ssh", ".gnupg", ".npm", ".nvm", ".conda",
             ".vscode-server", ".cursor-server", ".antigravity-ide-server", ".wetrobo", ".ipython", ".jupyter", ".mozilla", ".pki",
             "miniforge3", "miniconda3", "anaconda3", "node_modules", "__pycache__", "site-packages", ".git",
             ".venv", "venv", "snap"}
MAX_SEEN = 200_000


def of(member: str, home: Path | None = None, work: Path | None = None) -> dict:
    """{"member", "files": [{"path", "kb", "changed"}], "folders": {folder: count}, "cannot_look_inside": [...]}"""
    from hub import workspace
    home = home if home is not None else workspace.own_account(member)
    if home is None:                                    # works under the hub: there is no home to keep things in
        return {"member": member, "files": [], "folders": {}, "cannot_look_inside": []}
    work = (work if work is not None else workspace.workspace_dir(member)).resolve()
    files, closed, seen = [], [], 0
    for folder, dirs, names in os.walk(home, onerror=lambda e: closed.append(e.filename)):
        here = Path(folder)
        keep = []
        for d in dirs:
            p = here / d
            if d in TOOL_DIRS or p.resolve() == work or p.is_symlink():
                continue
            if here == home and d == "papers":          # a member's papers (hub/paper.py): theirs, not stray code
                continue
            if not os.access(p, os.R_OK | os.X_OK):
                closed.append(str(p))
                continue
            keep.append(d)
        dirs[:] = keep
        for n in names:
            seen += 1
            p = here / n
            if p.suffix.lower() in CODE and not (here == home and n.startswith(".")):   # .bashrc and the like
                try:
                    st = p.stat()
                except OSError:
                    continue
                files.append({"path": str(p.relative_to(home)), "kb": round(st.st_size / 1024, 1),
                              "changed": time.strftime("%Y-%m-%d", time.localtime(st.st_mtime))})
        if seen > MAX_SEEN:
            break
    folders: dict[str, int] = {}
    for f in files:
        top = f["path"].split("/")[0] if "/" in f["path"] else "."
        folders[top] = folders.get(top, 0) + 1
    return {"member": member, "files": sorted(files, key=lambda f: f["path"]), "folders": folders,
            "cannot_look_inside": sorted(str(Path(c).relative_to(home)) if str(c).startswith(str(home)) else str(c)
                                         for c in set(closed))}


def note(member: str, found: dict | None = None) -> str:
    """What the member reads at login, or "" when there is nothing outside the workspace."""
    from hub import apitree, workspace
    found = found if found is not None else of(member)
    if not found["files"]:
        return ""
    where = ", ".join(f"{k}/ ({n})" if k != "." else f"the home itself ({n})" for k, n in sorted(found["folders"].items()))
    return (f"  {len(found['files'])} code file(s) of yours are outside your workspace: {where}.\n"
            f"  The lab does not see them, find_api does not find them, and they are not credited to you.\n"
            f"  Move them into {workspace.workspace_dir(member)}/<area>/<a folder for the capability>/ "
            f"(areas: {', '.join(apitree.areas())}).\n"
            f"  Work you want for your own paper stays yours there too: ask your agent to claim it (claim_unit).")


def main() -> int:
    from hub import members
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--member")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    out = [of(m) for m in ([a.member] if a.member else members.members())]
    if a.json:
        print(json.dumps(out, indent=1, ensure_ascii=False))
        return 0
    for r in out:
        print(f"{r['member']}: {len(r['files'])} code file(s) outside the workspace"
              + (f"; cannot look inside {', '.join(r['cannot_look_inside'])}" if r["cannot_look_inside"] else ""))
        for f in r["files"][:40]:
            print(f"    {f['changed']}  {f['kb']:>8.1f} kB  {f['path']}")
        if len(r["files"]) > 40:
            print(f"    ... and {len(r['files']) - 40} more (--json for all)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
