"""What the lab's units need from an arm, looked at when the arm is taken - not found in the middle of a task.

A unit built on one arm reads values that were measured or made for that arm: its wrist's reach, its gripper's
full opening, a reach table, a rack's recorded colour. On another arm the value is missing and the unit stops
with a KeyError or goes wrong - at the step that needs it, an hour in:

- 2026-12-02 right table: arm2's roll was refused for want of the wrist's measured range (the other arm turned
  the cap that day).
- 2026-12-07 left table: no reach table for arm3 and arm4; the cap unit's cleanup died on arm3's missing
  gripper.max_opening_m; arm3's cap stroke was refused like arm2's roll. The cap was never turned.

So each unit says what it needs in a file beside its code, and acquire_arm / acquire_table answer with what
is missing on that arm ("not_ready_here"), each with why it matters and the command that provides it. Nothing
here refuses or stops anything: it is a list, and the agent decides.

    api/<area>/<unit>/needs.json
    {"what": "one line: what the unit does",
     "arm_profile": [{"path": "gripper.max_opening_m", "why": "...", "get": "..."},
                     {"any_of": ["limits.tool_roll_joint_rad", "reach_rad.6"], "why": "...", "get": "..."}],
     "arm_keyed_files": [{"file": "reach_table.json", "key": "arms.{arm}", "why": "...", "get": "... --arm {arm}"}],
     "calibrated_cameras": {"at_least": 2, "why": "...", "get": "..."},
     "object_fact": {"fact": "rack", "why": "...", "get": "..."}}

`path` is a dotted path into site/arms/<arm>.json; `{arm}` in key and get is the arm's name; a file is looked
for beside the needs.json (and beside the member's own copy of the unit in their workspace, which is the one
their code loads). A unit that finds a new need adds it here: the look back after a task says so.

    python3 hub/readiness.py arm3            # what is missing for arm3, per unit
    python3 hub/readiness.py                 # every arm of the bench
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
API = ROOT / "api"

# what the hub's own moves need of every arm (the units' needs are beside the units)
HUB_NEEDS = {
    "unit": "hub (every move)",
    "arm_profile": [
        {"path": "torque_model.gravity_scale",
         "why": "the early stop on a firm contact takes the arm's own weight off the joint torques with it; without "
                "it a contact is seen later",
         "get": "python3 admin/site/fit_torque_model.py {arm} --write (docs/DEPLOY.md, item 10)"},
        {"path": "torque_model.firm_rise_Nm",
         "why": "how much torque rise counts as a firm contact was measured for this arm; without it the default "
                "from another arm is used",
         "get": "python3 admin/site/measure_free_rise.py {arm} --write (docs/DEPLOY.md, item 10)"},
        {"path": "frame.table_up_m",
         "why": "heights above the table (rack decks, the reach ring, a hold point) are counted from this arm's "
                "measured table height; without it a fallback measured on another arm is used (5 mm off there)",
         "get": "python3 admin/site/measure_table_height.py {arm} --write --drill 10 (docs/DEPLOY.md, item 3)"},
        {"any_of": ["limits.tool_roll_joint_rad", "reach_rad.6"],
         "why": "how far this wrist really turns; without it a roll is planned with the model's range, which no "
                "real wrist reaches, and stalls mid-stroke",
         "get": "python3 admin/site/measure_wrist_reach.py {arm} --write (docs/DEPLOY.md, item 2)"},
    ],
    "calibrated_cameras": {"at_least": 2,
                           "why": "a small thing (a cap, a rim, a fingertip) is placed from two cameras' pictures; one "
                                  "camera's depth flattens it",
                           "get": "python3 hub/calibrate.py --arm {arm} (calibrate_camera)"},
}


def _get(node, path: str):
    for key in path.split("."):
        if not isinstance(node, dict) or key not in node:
            return None
        node = node[key]
    return node


def _has(value) -> bool:
    return value is not None and value != "" and value != [] and value != {}


def unit_needs(roots: list[Path] | None = None) -> list[dict]:
    """Every needs.json under the roots (default: the lab's api/), with the unit's name and folder."""
    out = []
    for root in roots or [API]:
        for path in sorted(root.glob("*/*/needs.json")):
            try:
                rec = json.loads(path.read_text())
            except (OSError, ValueError) as exc:
                out.append({"unit": f"{path.parent.parent.name}/{path.parent.name}", "folder": path.parent,
                            "unreadable": f"{type(exc).__name__}: {exc}"[:160]})
                continue
            out.append({**rec, "unit": f"{path.parent.parent.name}/{path.parent.name}", "folder": path.parent})
    return out


def _calibrated(arm: str) -> list[str]:
    from hub import registry, vision
    return sorted(c["name"] for c in registry.devices()["cameras"].values() if arm in vision.calibrated_arms(c["name"]))


def _objects_with(fact: str) -> list[str]:
    from hub import objects
    try:
        rows = objects.records()
    except Exception:                                   # noqa: BLE001 - a registry that cannot be read names none
        return []
    return sorted(r.get("name", "") for r in rows if (r.get("facts") or {}).get(fact))


def missing_for(need: dict, arm: str, profile: dict, workspace: Path | None = None) -> list[dict]:
    """What this unit needs of this arm and does not find: [{unit, missing, why, get}]."""
    unit, out = need.get("unit", "?"), []

    def add(what: str, item: dict) -> None:
        out.append({"unit": unit, "missing": what, "why": item.get("why", ""),
                    "get": (item.get("get") or "").replace("{arm}", arm)})

    if need.get("unreadable"):
        return [{"unit": unit, "missing": "its needs.json cannot be read", "why": need["unreadable"], "get": ""}]
    for item in need.get("arm_profile") or []:
        paths = item.get("any_of") or [item.get("path")]
        if not any(_has(_get(profile, p)) for p in paths if p):
            add(f"site/arms/{arm}.json " + " or ".join(str(p) for p in paths), item)
    for item in need.get("arm_keyed_files") or []:
        key = (item.get("key") or "").replace("{arm}", arm)
        folders = [need.get("folder")]
        if workspace is not None and need.get("folder") is not None:
            own = workspace / need["folder"].parent.name / need["folder"].name
            folders = [own] if (own / item["file"]).is_file() else folders      # the copy their code loads
        for folder in [f for f in folders if f is not None]:
            try:
                data = json.loads((folder / item["file"]).read_text())
            except (OSError, ValueError):
                data = None
            if not _has(_get(data, key)):
                add(f"{key} in {(folder / item['file']).relative_to(ROOT) if ROOT in (folder / item['file']).parents else folder / item['file']}", item)
    cams = need.get("calibrated_cameras")
    if cams:
        have = _calibrated(arm)
        if len(have) < int(cams.get("at_least", 1)):
            add(f"{cams.get('at_least', 1)} cameras calibrated for {arm} (now: {', '.join(have) or 'none'})", cams)
    fact = need.get("object_fact")
    if fact and not _objects_with(fact.get("fact", "")):
        add(f"an object with recorded {fact.get('fact')} facts", fact)
    return out


def check(arm: str, member: str = "") -> dict:
    """What is missing on this arm for the hub's moves and for each unit that says what it needs."""
    from hub import registry
    profile = {a["name"]: a for a in registry.arms()}.get(arm)
    if profile is None:
        raise KeyError(f"no arm called {arm}")
    workspace = None
    if member:
        try:
            from hub import workspace as ws
            workspace = ws.workspace_dir(member)
        except Exception:                               # noqa: BLE001 - no workspace: the lab's copies are looked at
            workspace = None
    needs = [HUB_NEEDS, *unit_needs()]
    merged: dict[str, dict] = {}                        # one row per missing thing, with every unit that needs it
    for need in needs:
        for row in missing_for(need, arm, profile, workspace):
            if row["missing"] in merged:
                merged[row["missing"]]["units"].append(row["unit"])
            else:
                merged[row["missing"]] = {"missing": row["missing"], "units": [row["unit"]], "why": row["why"],
                                          "get": row["get"]}
    return {"arm": arm, "units_asked": len(needs), "not_ready": list(merged.values())}


def for_agent(arm: str, member: str = "") -> dict:
    """The part of an acquire_arm answer: {} when nothing is missing."""
    try:
        rows = check(arm, member)["not_ready"]
    except Exception:                                   # noqa: BLE001 - never in the way of a lease
        return {}
    if not rows:
        return {}
    return {"not_ready_here": rows,
            "not_ready_note": f"what the lab's units need of {arm} and do not find (hub/readiness.py). Nothing is "
                              "refused, and nothing here is a reason to stop: a unit listed here uses a default "
                              "from another arm, or stops at the step that needs the value. Provide what your task "
                              "uses if you can (each `get` is the command; most write site/, which an agent's "
                              "sandbox may not reach); if you cannot, go on with the default and say in your report "
                              "what you went without. (2026-12-08: an agent gave up a pickup before moving because "
                              "arm1's firm-contact numbers were missing; the stop works with defaults.)"}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("arm", nargs="?")
    p.add_argument("--member", default="")
    a = p.parse_args(argv)
    from hub import registry
    arms = [a.arm] if a.arm else [x["name"] for x in registry.arms()]
    for arm in arms:
        out = check(arm, a.member)
        print(f"{arm}: {len(out['not_ready'])} missing ({out['units_asked']} units asked)")
        for row in out["not_ready"]:
            print(f"  {row['missing']}   (needed by: {', '.join(row['units'])})\n      why: {row['why']}\n"
                  f"      get: {row['get']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
