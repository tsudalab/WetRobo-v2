"""New areas: an agent may open one, with one line saying what belongs there.

Operator, firstbench, 2026-12-02. The areas (api/AREAS.json: grasp, carry, cap, ...) were first made a fixed list
with other/ for what fitted none — and the operator called that a bad move: a list nobody may add to pushes work
into the wrong area or into a drawer of leftovers, and the tree stops following what the lab actually does. So
an area is added by whoever needs it, at the moment they need it, at the price of one sentence:

    new_area(name, what_belongs)      hub tool; python3 hub/areas.py <name> "<what belongs there>"

It is careful in two cheap ways, neither of which stops anyone. If an existing area already seems to cover the
description, the first call says which and why, and the same call with confirm=true creates the area anyway. And
every new area is in the daily digest with its author and its sentence, so the person who runs the bench sees
the tree grow and can merge two areas later. A name is turned down only when it cannot work: one that git
ignores, one the tree already uses for something else (tasks, knowledge), or one a workspace made from the kit
already has for its own folders (robot, src, ...).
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
REQUESTS = ROOT / "state" / "area_requests"
# folders a workspace or the hub already has under these names: not areas, and never to be mistaken for one
TAKEN = {"tasks", "knowledge", "hub", "api", "site", "vendor", "admin", "docs", "state", "workspaces", "robot",
         "src", "tests", "test", "demo", "media", "rollout", "proven", "skills", "experiments", "shared",
         "methods", "designs", "bin", "data", "outputs", "logs", "tmp", "archive", "prompts", "code", "scripts",
         "references", "agents", "assets"}
WORD = re.compile(r"[a-z]{4,}")
COMMON = {"with", "from", "that", "this", "what", "which", "into", "them", "their", "there", "other", "above",
          "none", "fits", "yet", "the", "and", "for", "its", "before", "after", "while", "over", "under"}


def _words(text: str) -> set[str]:
    return {w[:-1] if w.endswith("s") and len(w) > 4 else w for w in WORD.findall(text.lower())} - COMMON


def similar(name: str, what: str, root: Path | None = None) -> list[dict]:
    """Existing areas whose name or description shares words with the new one's: [{"area", "says", "shared"}]."""
    from hub import apitree
    new = _words(name.replace("_", " ") + " " + what)
    out = []
    for area, says in apitree.areas(root or apitree.API).items():
        if area == "other":
            continue
        shared = sorted(new & _words(area.replace("_", " ") + " " + says))
        named = area in name or name in area or area in what.lower().split()
        if named or len(shared) >= 2:
            out.append({"area": area, "says": says, "shared": shared})
    return out


def why_not(name: str, hub: Path = ROOT) -> str | None:
    """A reason this name cannot be an area, or None."""
    from hub import apitree
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,23}", name):
        return "an area's name is one lower-case word, 3 to 24 letters (letters, digits, _): what the bench does there"
    if name in TAKEN:
        return f"{name}/ already means something else in the hub or in a workspace made from the kit"
    from hub import paper
    if name in paper.PAPER_FOLDERS or name in ("draft", "drafts", "figures", "writing"):
        return (f"{name}/ would hold a paper, and api/ is for what the robot can do: a paper lives in its author's "
                f"~/papers/<name>/ (python3 hub/paper.py start <name>), private and never shared into api/")
    if name in apitree.areas(hub / "api"):
        return f"{name}/ is an area already"
    if (hub / ".git").exists():
        ignored = subprocess.run(["git", "-c", f"safe.directory={hub}", "check-ignore", "-q", f"api/{name}/unit/run.py"],
                                 cwd=str(hub)).returncode == 0
        if ignored:
            return f"git ignores api/{name}/ in this repository (.gitignore): nothing put there would be shared"
    return None


def _workspace_areas(ws: Path) -> dict:
    try:
        return json.loads((ws / "AREAS.json").read_text())
    except (OSError, ValueError):
        return {}


def request(name: str, what: str, member: str, confirm: bool = False, workspace: Path | None = None,
            hub: Path = ROOT) -> dict:
    """Open a new area. It exists in the member's workspace at once, and in the common tree within the minute."""
    name, what = name.strip().lower(), " ".join(what.split())
    reason = why_not(name, hub)
    if reason:
        return {"created": False, "note": reason}
    if len(what) < 12:
        return {"created": False, "note": "say in a sentence what belongs there (it is what the next agent reads "
                                          "to decide where its own work goes)"}
    alike = similar(name, what, hub / "api")
    if alike and not confirm:
        return {"created": False, "similar": alike,
                "note": "these areas already seem to cover it. If one does, put the work there. If this is a "
                        "different kind of work, call again with confirm=true and it is created."}
    if workspace is not None and workspace.is_dir():       # the agent can write there now
        listed = _workspace_areas(workspace)
        listed[name] = what
        (workspace / "AREAS.json").write_text(json.dumps(listed, indent=1, ensure_ascii=False) + "\n")
        (workspace / name).mkdir(exist_ok=True)
    REQUESTS.mkdir(parents=True, exist_ok=True)
    record = {"name": name, "what": what, "by": member, "when": time.strftime("%Y-%m-%d %H:%M"),
              "when_s": time.time(), "status": "pending", "similar_at_the_time": [a["area"] for a in alike]}
    (REQUESTS / f"{name}.json").write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    out = {"created": True, "area": name, "what": what,
           "note": f"write in {name}/<a folder for the capability>/ in your workspace; it is shared like any "
                   f"other unit when you release the arm"}
    try:                                                    # the operator's own session can finish it here
        out["in_common_tree"] = bool(take_in(name, hub))
    except OSError:
        out["in_common_tree"] = False                       # the hub's loop does it within the minute
    return out


def take_in(name: str, hub: Path = ROOT) -> bool:
    """The operator's side: add a requested area to api/AREAS.json, make its folder, commit. False if not pending."""
    path = REQUESTS / f"{name}.json"
    try:
        record = json.loads(path.read_text())
    except (OSError, ValueError):
        return False
    if record.get("status") != "pending":
        return False
    api = hub / "api"
    listed = json.loads((api / "AREAS.json").read_text())
    if name not in listed:
        tail = {"other": listed.pop("other")} if "other" in listed else {}
        listed = {**listed, name: record["what"], **tail}  # other/ stays last
        (api / "AREAS.json").write_text(json.dumps(listed, indent=1, ensure_ascii=False) + "\n")
    (api / name).mkdir(exist_ok=True)
    (api / name / "README.md").write_text(f"# {name}/\n\n{record['what']}\n\nOpened by {record['by']} on "
                                          f"{record['when'][:10]} (`new_area`).\n")
    if (hub / ".git").exists():
        from hub import registry
        git = ["git", "-c", f"safe.directory={hub}", "-c", f"user.name={record['by'] or 'hub'}",
               "-c", f"user.email={record['by'] or 'hub'}@{registry.site().get('name') or 'hub'}"]
        subprocess.run([*git, "add", "--", "api/AREAS.json", f"api/{name}/README.md"], cwd=str(hub), capture_output=True)
        subprocess.run([*git, "commit", "-q", "-m", f"New area {name}/: {record['what']}\n\nOpened by {record['by']} "
                        f"with new_area.", "--", "api/AREAS.json", f"api/{name}/README.md"], cwd=str(hub),
                       capture_output=True)
    acls = hub / "admin" / "hub_acls.sh"                    # members write records into an area's folder
    if acls.is_file():
        subprocess.run(["bash", str(acls), str(hub)], capture_output=True, timeout=120)
    record.update(status="added", added=time.strftime("%Y-%m-%d %H:%M"))
    path.write_text(json.dumps(record, indent=1, ensure_ascii=False) + "\n")
    return True


def take_in_pending(hub: Path = ROOT) -> list[str]:
    done = []
    for path in sorted(REQUESTS.glob("*.json")) if REQUESTS.is_dir() else []:
        try:
            if json.loads(path.read_text()).get("status") == "pending" and take_in(path.stem, hub):
                done.append(path.stem)
        except (OSError, ValueError):
            continue
    return done


def opened_since(since_s: float) -> list[dict]:
    out = []
    for path in sorted(REQUESTS.glob("*.json")) if REQUESTS.is_dir() else []:
        try:
            record = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if record.get("when_s", 0) >= since_s:
            out.append(record)
    return out


def main() -> int:
    from hub import identity, workspace
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("name")
    p.add_argument("what")
    p.add_argument("--confirm", action="store_true")
    a = p.parse_args()
    member = identity.current_member()
    ws = Path(workspace.workspace_dir(member)) if member else None
    print(json.dumps(request(a.name, a.what, member or "operator", a.confirm, ws), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
