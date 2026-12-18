"""Who built what in the common tree, and what someone is writing up.

Operator, firstbench, 2026-12-02: everything a member's agent builds is shared with the lab at once — and people
also want their own work to be theirs: to cite it, to write a paper about it. So the two are kept apart. Sharing
is automatic (hub/commontree.py); *credit* is read from the repository's history and shown wherever a unit is
(find_api, api/CREDITS.md); and a member can put a *claim* on a unit — "I am writing this up" — which everyone
sees and which asks others to talk to them before publishing work built on it. A claim does not hide anything.

    python3 hub/credits.py                 # api/CREDITS.md from the history (state/credits.json is the cache)
    python3 hub/credits.py --unit cap/cap_rotation

    hub tools: credits, claim_unit, release_claim
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CACHE = ROOT / "state" / "credits.json"
CLAIMS = ROOT / "state" / "claims.json"
NOT_PEOPLE = {"hub", "review", "codex", "claude", ""}
from hub import registry  # noqa: E402

# other names (git authors, Slack) that are one of this lab's members: site/registry/site.json "same_person"
SAME_PERSON = {str(k).lower(): v for k, v in (registry.site().get("same_person") or {}).items()}


def _old_paths() -> dict[str, list[str]]:
    """unit -> where it lived before the re-layout of 2026-12-01 (its history is under those paths)."""
    try:
        layout = json.loads((ROOT / "admin" / "layout_20261201" / "layout.json").read_text())["layout"]
    except (OSError, ValueError, KeyError):
        return {}
    out: dict[str, list[str]] = {}
    for old, new in layout.items():
        out.setdefault(new[len("api/"):], []).append(old)
    return out


def history(unit: str, old: dict[str, list[str]] | None = None) -> dict:
    """{"first": {"by", "on"}, "people": {name: commits}, "last_on"} for one unit, from git."""
    old = _old_paths() if old is None else old
    paths = [f"api/{unit}", *old.get(unit, [])]
    log = subprocess.run(["git", "-c", f"safe.directory={ROOT}", "log", "--format=%an%x09%ad", "--date=short", "--", *paths],
                         cwd=str(ROOT), capture_output=True, text=True, timeout=120).stdout
    people: dict[str, int] = {}
    rows = []
    for line in log.splitlines():
        name, _, day = line.partition("\t")
        name = SAME_PERSON.get(name.strip().lower(), name.strip().lower())
        if name in NOT_PEOPLE:
            continue
        people[name] = people.get(name, 0) + 1
        rows.append((day, name))
    if not rows:
        return {"people": {}}
    first = min(rows)
    return {"first": {"by": first[1], "on": first[0]}, "people": people, "last_on": max(rows)[0]}


def build(units: list[str] | None = None) -> dict:
    """The cache for every unit (or only the given ones, after a take-in)."""
    from hub import apitree
    try:
        cache = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        cache = {}
    old = _old_paths()
    todo = units if units is not None else [str(d.relative_to(apitree.API)) for d in apitree.unit_dirs()]
    for unit in todo:
        cache[unit] = history(unit, old)
    if units is None:
        cache = {u: cache[u] for u in todo}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, indent=0, sort_keys=True))
    tmp.replace(CACHE)
    return cache


def claims() -> dict:
    try:
        return json.loads(CLAIMS.read_text())
    except (OSError, ValueError):
        return {}


def claim(unit: str, member: str, purpose: str, until: str = "") -> dict:
    """Say that you are writing this unit up. Everyone sees it; nothing is hidden or locked."""
    from hub import apitree
    if not (apitree.API / unit).is_dir() and apitree.find_unit(unit.split("/")[-1]) is None:
        raise KeyError(f"no unit {unit!r} in the common tree yet: a claim is on something the lab can see "
                       f"(give it a SKILL.md or tests and release the arm; then claim it)")
    if not purpose.strip():
        raise ValueError("say what it is for (the paper, the thesis chapter, the talk)")
    found = apitree.find_unit(unit.split("/")[-1])
    key = unit if (apitree.API / unit).is_dir() else str(found.relative_to(apitree.API))
    table = claims()
    held = table.get(key)
    if held and held.get("by") != member:
        return {"claimed": False, "unit": key, "already": held,
                "note": f"{held['by']} is writing this up ({held['for']}); talk to them — two claims on one unit are "
                        f"settled between people, not by the hub"}
    table[key] = {"by": member, "for": purpose.strip()[:300], "since": time.strftime("%Y-%m-%d"),
                  **({"until": until} if until else {})}
    CLAIMS.parent.mkdir(parents=True, exist_ok=True)
    tmp = CLAIMS.with_suffix(".tmp")
    tmp.write_text(json.dumps(table, indent=1, ensure_ascii=False, sort_keys=True))
    tmp.replace(CLAIMS)
    return {"claimed": True, "unit": key, **table[key],
            "note": "everyone still uses it; find_api and api/CREDITS.md now say you are writing it up"}


def release_claim(unit: str, member: str) -> dict:
    table = claims()
    held = table.get(unit)
    if not held:
        return {"released": False, "note": "no claim on it"}
    if held.get("by") != member:
        return {"released": False, "note": f"it is {held['by']}'s claim"}
    table.pop(unit)
    CLAIMS.write_text(json.dumps(table, indent=1, ensure_ascii=False, sort_keys=True))
    return {"released": True, "unit": unit}


def of(path_or_unit: str) -> dict:
    """Credit and claim for a unit, or for the unit a path under api/ belongs to."""
    parts = Path(path_or_unit).parts
    if "api" in parts:
        parts = parts[parts.index("api") + 1:]
    unit = "/".join(parts[:2])
    try:
        cache = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        cache = {}
    out = dict(cache.get(unit) or {})
    held = claims().get(unit)
    if held:
        out["claim"] = held
    return {"unit": unit, **out} if out else {}


def markdown(cache: dict | None = None) -> str:
    cache = cache if cache is not None else build()
    held = claims()
    lines = ["# Who built what", "",
             "From the repository's history (`python3 hub/credits.py` writes this file). A unit's first author is who",
             "first committed it; the others are everyone who changed it since. Sharing a unit does not give it away:",
             "cite the people in this table when you publish work built on a unit, and where a row says someone is",
             "writing it up, talk to them first. `claim_unit` puts your own name in that column.", "",
             "| unit | first built by | on | also worked on by | being written up |", "|---|---|---|---|---|"]
    for unit in sorted(cache):
        rec = cache[unit]
        if not rec.get("first"):
            continue
        others = ", ".join(n for n in sorted(rec["people"], key=lambda n: -rec["people"][n]) if n != rec["first"]["by"])
        c = held.get(unit)
        note = f"{c['by']}: {c['for']}" + (f" (until {c['until']})" if c.get("until") else "") if c else ""
        lines.append(f"| `{unit}` | {rec['first']['by']} | {rec['first']['on']} | {others} | {note} |")
    return "\n".join(lines) + "\n"


def refresh_table() -> bool:
    """Rewrite api/CREDITS.md when a claim or a take-in is newer than it (the hub's own loop calls this: a
    member's process cannot write api/). True when the file changed."""
    table = ROOT / "api" / "CREDITS.md"
    try:
        written = table.stat().st_mtime
    except OSError:
        written = 0.0
    newest = max((f.stat().st_mtime for f in (CACHE, CLAIMS) if f.is_file()), default=0.0)
    if newest <= written:
        return False
    try:
        cache = json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return False
    text = markdown(cache)
    if table.is_file() and table.read_text() == text:
        os.utime(table)
        return False
    table.write_text(text)
    return True


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--unit")
    a = p.parse_args()
    if a.unit:
        print(json.dumps({**history(a.unit), "claim": claims().get(a.unit)}, indent=2, ensure_ascii=False))
        return 0
    text = markdown()
    (ROOT / "api" / "CREDITS.md").write_text(text)
    print(f"api/CREDITS.md: {text.count(chr(10)) - 9} units")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
