"""Phase A: move tracked files to the new layout with git mv (run in the worktree)."""
import json, subprocess, sys
from pathlib import Path
REPO = Path(".").resolve()
L = json.load(open(Path(__file__).with_name("layout.json")))["layout"]
FIXED = [("tasks", "api/tasks"), ("proven", "api/tasks/proven"), ("registry/knowledge", "api/knowledge"),
         ("arms", "site/arms"), ("registry", "site/registry"),
         ("bin", "admin/bin"), ("printer", "admin/printer"), ("sam3", "admin/sam3"), ("examples", "admin/examples")]

def git(*a, check=True):
    return subprocess.run(["git", *a], cwd=REPO, capture_output=True, text=True, check=check)

def mv(old: str, new: str, merged: list):
    src, dst = REPO / old, REPO / new
    if not src.exists():
        return
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        git("mv", old, new)
        return
    for child in sorted(src.iterdir()):                       # one capability, one folder: merge
        target = dst / child.name
        if target.exists():
            if child.is_dir() and target.is_dir():
                mv(f"{old}/{child.name}", f"{new}/{child.name}", merged)
                continue
            raise SystemExit(f"collision: {old}/{child.name} and {new}/{child.name}")
        git("mv", f"{old}/{child.name}", f"{new}/{child.name}")
    merged.append((old, new))

merged = []
for old, new in sorted(L.items(), key=lambda kv: (not kv[0].startswith("shared/"), kv[0])):   # skills/experiments first
    mv(old, new, merged)
for old, new in FIXED:
    mv(old, new, merged)
left = [p for p in ("shared", "methods", "designs", "tasks", "proven", "arms", "registry", "bin", "printer", "sam3", "examples")
        if (REPO / p).exists() and any(f.is_file() for f in (REPO / p).rglob("*"))]
print("merged folders:", merged)
print("left behind:", {p: [str(f.relative_to(REPO)) for f in (REPO / p).rglob("*") if f.is_file()][:5] for p in left})
print("top level:", sorted(p.name for p in REPO.iterdir() if not p.name.startswith(".")))
print("api areas:", {a.name: sum(1 for _ in a.iterdir()) for a in sorted((REPO / "api").iterdir()) if a.is_dir()})
