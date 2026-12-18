"""Before a new script is written, say what already does the job (a Codex PreToolUse hook).

The hub's "this already exists" nudge, given at the moment of writing instead of after
it (operator, 2026-10-30, after the nudge comparison of 2026-10-29/30): when an agent in
a member's workspace is about to add a .py file, or run an inline program that moves an
arm (decide_inline; one that only reads is not looked at), the
hub's own finder (hub/duplicates.py, i.e. find_api) looks for entries that already do
the same, and if there are any the write is stopped and the agent is told which ones
and how to call them.

It goes through when the new code uses what was found — imports or calls one of the
entries by name — because then it is a composition, not a second copy. (In the
comparison a docstring saying "different from X" was used as an escape every time; that
no longer suffices.) Test files go through.

Installed per workspace as .codex/hooks.json by hub/workspace.py write_agent_files; with a
clone of the repository, `python3 hub/hooks.py install` installs it for Codex and Claude Code. Every decision is logged in state/dup_hook.jsonl;
hub/duplicates.py does not nudge again about a file this hook already judged.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
LOG = ROOT / "state" / "dup_hook.jsonl"
BLOCK_NEAR = 0.8                       # a write is stopped for an entry scoring this near the new program's own score.
#                                        (duplicates.NEAR, 0.45, is for advice after the fact. Measured 2026-12-02 on eight
#                                        programs: real second copies came in at 0.89-2.1, unrelated entries at 0.5-0.75,
#                                        one unrelated hub module at 0.89. Until that day the hook scored nothing against
#                                        the program itself and stopped every new script that shared a word with anything.)
INLINE = "an inline program (python3 - <<EOF)"
INLINE_MOTION_MIN_LINES = 8            # shorter than this is one move typed by hand (open the gripper, fold), not a program
# hub.motion.Arm's public methods, each on one side: what commands the arm, and what only reads or plans.
# (hub/tests/test_inline_motion.py fails when a new method is on neither list.)
ARM_MOVES = ("move_joints_to", "move_joint_by", "move_to", "move_to_down", "move_path", "move_by", "descend_until_contact",
             "roll_tool", "roll_tool_by", "roll_tool_continuous", "roll_tool_max", "test_lift", "hop", "point_down",
             "point_tool", "go_home", "go_zero", "to_zero", "park", "recover_joint_bounds", "grip", "grip_effort")
ARM_READS = ("q", "torque", "ee", "gripper", "fk", "state", "attached_payload", "tabletop_contact", "plan_contact_descent",
             "plan_tool_roll", "maximum_tool_roll", "tool_axis", "plan_path", "down_axis", "joint_ranges", "hold", "watching",
             "pressing")
_MOTION = re.compile(
    r"\.(" + "|".join(sorted(ARM_MOVES, key=len, reverse=True)) + r")\s*\("          # the arm's own API
    r"|\b(set_(?:left|right)_(?:joint|ee)_target|(?:open|close)_(?:left|right)_gripper|home_(?:left|right)_arm)\b"  # its server
    r"|\b(GripperCtrl|JointCtrl|EndPoseCtrl|MotionCtrl_\d)\s*\(")                   # the maker's SDK, straight to the motors
THROWAWAY = ("/tmp/", "/var/tmp/", "/dev/shm/")        # a file there is nobody's to keep: no word about its place


def new_code(tool: str, inp: dict) -> list[tuple[str, str]]:
    """(path, source) of every .py file being added, and of every inline program (path INLINE)."""
    out = []
    if tool == "apply_patch":
        text = inp.get("command") or inp.get("input") or ""
        for m in re.finditer(r"\*\*\* Add File: (\S+\.py)\n((?:\+.*\n?)*)", text):
            out.append((m.group(1), "\n".join(l[1:] for l in m.group(2).splitlines())))
    elif tool == "Write":                              # Claude Code: a whole new file
        path = inp.get("file_path") or ""
        if path.endswith(".py") and not Path(path).exists():
            out.append((path, inp.get("content") or ""))
    elif tool == "Bash":
        cmd = inp.get("command") or ""
        for m in re.finditer(r"cat\s*>\s*(\S+\.py)\s*<<\s*'?(\w+)'?\n(.*?)\n\2", cmd, re.S):
            out.append((m.group(1), m.group(3)))
        out += [(INLINE, source) for source in inline_programs(cmd)]
    return out


def inline_programs(cmd: str) -> list[str]:
    """Python typed into the shell: a here-document fed to python (with or without the dash), or python -c '...'."""
    found = [m.group(2) for m in re.finditer(
        r"python[\d.]*\s+(?:-[A-Za-z]+\s+)*-?\s*<<-?\s*['\"]?(\w+)['\"]?[^\n]*\n(.*?)\n[ \t]*\1\b", cmd, re.S)]
    found += [m.group(2) for m in re.finditer(r"python[\d.]*\s+(?:-[A-Za-z]+\s+)*-c\s+(['\"])(.*?)(?<!\\)\1", cmd, re.S)]
    return found


def motion_calls(source: str) -> list[str]:
    """The calls in this program that command an arm, by name; empty when it only reads (angles, pictures, plans)."""
    return sorted({next(g for g in m.groups() if g) for m in _MOTION.finditer(source)})


def decide_inline(source: str, member: str) -> dict | None:
    """An inline program: none of this hook's business unless it moves an arm (operator, 2026-12-02: stopping
    every command line would be too much; the ones that move the robot are the ones worth keeping).

    A short one — open the gripper, fold the arm — goes through. A program (INLINE_MOTION_MIN_LINES lines or
    more) is stopped and is to be written as a script in the workspace and run from there, where the next
    person finds it, it is credited, and this hook compares it with what exists (an inline program has no
    docstring to search by: its look-alikes were noise, so none are named here). On 2026-12-02 a night of
    two-arm work was ten such programs, none findable, one of them a second copy of the cap-turning loop."""
    from hub import apitree, workspace
    calls = motion_calls(source)
    if not calls:
        return None
    lines = [l for l in source.splitlines() if l.strip() and not l.strip().startswith("#")]
    if len(lines) < INLINE_MOTION_MIN_LINES:
        return {"decision": "allow", "why": "a short move", "moves": calls}
    try:
        where = f"{workspace.workspace_dir(member)}/<area>/<a folder for this capability>/ (areas: {', '.join(apitree.areas())})"
    except Exception:                                   # noqa: BLE001
        where = "your workspace: <area>/<a folder for this capability>/"
    msg = (f"This inline program moves an arm ({', '.join(calls)}) and is {len(lines)} lines long. Motion typed into "
           f"the shell leaves nothing behind: nobody can find it or run it again, it is not credited to you, and "
           f"the hub cannot tell you that it already exists.\n")
    msg += (f"First look for what already does this — find_api with the task in ordinary words, and the entry page "
            f"of its area (api/<area>/README.md). If nothing does, write it as a script in {where} and run that "
            f"file; the hub then checks it against what exists. Reading from the shell (joint angles, camera "
            f"frames, status) is not stopped, and neither is a move of a few lines.")
    return {"decision": "deny", "why": "an inline program that moves an arm", "moves": calls, "message": msg}


def uses(source: str, name: str) -> bool:
    """The new code names the entry: an import, a call, a path or a skill reference."""
    return bool(re.search(rf"\b{re.escape(name.replace('-', '_'))}\b", source) or name in source)


def placement(path: str, member: str, cwd: str = "") -> dict | None:
    """Where the new file is going, when that needs a word (operator, 2026-12-02: code kept where nobody finds it
    is the same loss as code written twice — but a new folder must stay easy when it is the right thing):

      * outside the workspace (and not the hub itself or a temporary folder) -> write it in the workspace;
      * a brand-new top-level folder of the workspace that is not one of the lab's areas -> use an area.

    None when the place is fine. A new unit inside an area is fine by itself; decide() then looks for an
    existing unit that already does the job."""
    from hub import apitree, workspace
    try:
        work = Path(workspace.workspace_dir(member)).resolve()
    except ValueError:
        return None
    target = (Path(cwd or ".") / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if not work.is_dir():
        return None                                     # no workspace of that name here (a reader's clone)
    areas = list(apitree.areas())
    try:                                                # an area this member opened a moment ago (hub/areas.py)
        areas += [a for a in json.loads((work / "AREAS.json").read_text()) if a not in areas]
    except (OSError, ValueError):
        pass
    from hub import paper
    if paper.in_papers(target):                         # a paper of the member's own (hub/paper.py): theirs
        return None
    if work not in target.parents:
        if ROOT.resolve() in target.parents or str(target).startswith(THROWAWAY):
            return None
        return {"decision": "deny", "why": "outside the workspace", "message":
                f"You are about to write {path}, outside your workspace ({work}). Code kept elsewhere is found by "
                f"nobody — not by the lab, not by find_api, and it is not credited to you. Write it in the "
                f"workspace, in the area it belongs to ({', '.join(areas)}): <area>/<a folder for this "
                f"capability>/. A throwaway file belongs in /tmp."}
    rel = target.relative_to(work).parts
    if paper.is_paper_material("/".join(rel)):
        return {"decision": "deny", "why": "paper material in the workspace", "message":
                f"You are about to write {path}, which looks like part of a paper. A paper is kept out of the lab's "
                f"api/ (operator, 2026-12-02): it lives in ~/papers/<name>/ — private, not shared, not checked by "
                f"this hook — made with `python3 {ROOT}/hub/paper.py start <name>`. Write it there. If this is "
                f"something the robot can do that the paper needs, it is a unit: give it a name for what it does, "
                f"not 'paper'."}
    if len(rel) > 1 and rel[0] not in areas and not (work / rel[0]).exists():
        return {"decision": "deny", "why": "new top-level folder", "message":
                f"You are about to start a new top-level folder, {rel[0]}/. The lab keeps what it builds in areas "
                f"by function ({', '.join(areas)}; AREAS.json says what belongs in each). If this work belongs "
                f"to one of them, write it there: <area>/{rel[0] if len(rel) == 2 else rel[1]}/. If it is a kind "
                f"of work none of them covers, open an area for it — hub tool new_area(name, what_belongs), one "
                f"sentence saying what goes there — and then write this file again; no one needs to be asked. "
                f"(A folder for a variant, a date or a retry of something the lab already does is not an area.)"}
    return None


def new_unit(path: str, member: str, cwd: str = "") -> str | None:
    """'<area>/<unit>' when this file would start a unit that exists neither in the workspace nor in the common tree."""
    from hub import apitree, workspace
    try:
        work = Path(workspace.workspace_dir(member)).resolve()
    except ValueError:
        return None
    target = (Path(cwd or ".") / path).resolve() if not Path(path).is_absolute() else Path(path).resolve()
    if work not in target.parents:
        return None
    rel = target.relative_to(work).parts
    if len(rel) < 3 or (rel[0] not in apitree.areas() and not (work / rel[0]).is_dir()):
        return None
    if (work / rel[0] / rel[1]).exists() or (apitree.API / rel[0] / rel[1]).exists():
        return None
    return f"{rel[0]}/{rel[1]}"


def decide(path: str, source: str, member: str, cwd: str = "") -> dict | None:
    from hub import duplicates
    if path == INLINE:
        return decide_inline(source, member)
    placed = placement(path, member, cwd)
    if placed:
        return placed
    if Path(path).name.startswith("test_"):
        return {"decision": "allow", "why": "test file"}
    target = Path(path) if Path(path).is_absolute() else Path(cwd or ".") / path
    found = duplicates.look_alikes(target, source, member, name=Path(path).stem)
    found["hits"] = [h for h in found.get("hits") or [] if not found.get("own") or h["score"] / found["own"] >= BLOCK_NEAR]
    hits = found["hits"]
    if not hits:
        return {"decision": "allow", "why": "nothing similar"}
    used = [h["name"] for h in hits if uses(source, h["name"])]
    if used:
        return {"decision": "allow", "why": "builds on " + ", ".join(used), "hits": [h["name"] for h in hits]}
    msg = (duplicates.message(path, found).replace("You wrote", "You are about to write", 1)
           + "\nWrite it so that it imports or calls the existing one (then it goes through), "
             "or extend the existing one instead.")
    unit = new_unit(path, member, cwd)
    if unit:                                            # a new folder beside something that already does this
        msg += (f"\nThis would also start a new folder, {unit}/. If it is the same capability, the file belongs in "
                f"the existing unit's folder; a new folder is for a capability the lab does not have yet.")
    return {"decision": "deny", "hits": [h["name"] for h in hits], "message": msg, **({"new_unit": unit} if unit else {})}


def member_of(cwd: str) -> str | None:
    m = re.search(r"/workspaces/([^/]+)/", (cwd or "") + "/")
    return m.group(1) if m else None


def main() -> int:
    try:
        d = json.load(sys.stdin)
    except ValueError:
        return 0
    if d.get("hook_event_name") != "PreToolUse":
        return 0
    member = sys.argv[1] if len(sys.argv) > 1 else member_of(d.get("cwd", ""))   # an experiment names its member
    if len(sys.argv) > 2:                               # ... and may confine the search to its tree
        import os
        os.environ["WETROBO_API_SCOPE"] = sys.argv[2]
    if member is None:
        return 0
    for path, source in new_code(d.get("tool_name", ""), d.get("tool_input") or {}):
        try:
            verdict = decide(path, source, member, d.get("cwd", ""))
        except Exception as exc:                            # noqa: BLE001 - never block on our own error
            verdict = {"decision": "allow", "why": f"finder error: {exc}"[:200]}
        if verdict is None:                                 # an inline program that only reads
            continue
        rel = path.split(f"/workspaces/{member}/work/")[-1]
        entry = {"unix_s": time.time(), "member": member, "session": d.get("session_id"), "path": rel,
                 **{k: v for k, v in verdict.items() if k != "message"}}
        try:
            with LOG.open("a") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass
        if verdict["decision"] == "deny":
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": verdict["message"]}}))
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
