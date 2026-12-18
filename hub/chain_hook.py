"""Fold repeated steps into one API, said at the moment of the next repeat (a Codex PreToolUse hook).

The hub's "you keep running these steps by hand" nudge (hub/chains.py), given as the
agent is about to run them again instead of after a scan: before a tool call in a
member's workspace, the session's own transcript is read for the steps it ran (scripts
and hub tools, chains.steps_in) and the step about to run is added. If that completes
the MIN_REPEATS-th repeat of a sequence of two or more steps, the call is stopped and the
agent gets chains.proposal: the steps, the count, which arguments changed between
repeats, what already composes them, and how to fold them. The same chain is said again
only after ESCALATE_AFTER more repeats by hand, as the steer version does.

Installed per workspace beside hub/dup_hook.py (hub/workspace.py write_codex_hooks).
Decisions go to state/chain_hook.jsonl; chains.escalate skips chains this hook has said.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
LOG = ROOT / "state" / "chain_hook.jsonl"
STATE_DIR = ROOT / "state" / "chain_hook"


def pending_steps(tool: str, inp: dict) -> list[tuple[str, str]]:
    """The steps the call about to run would be (scripts and hub tools), as chains counts them."""
    from hub import chains
    if tool.startswith("mcp__wetrobo__"):
        name = tool[len("mcp__wetrobo__"):]
        return [] if name in chains.QUIET_TOOLS else [(f"mcp:{name}", f"{name}({json.dumps(inp, ensure_ascii=False)[:300]})")]
    out = []
    for key in ("command", "cmd"):
        if isinstance(inp.get(key), str):
            out += chains._from_command(inp[key])
    for value in inp.values():                           # a code-mode block: exec_command calls inside
        if not isinstance(value, str) or key_in(value, out):
            continue
        for cmd in re.findall(r'cmd"?\s*:\s*"((?:[^"\\]|\\.)*)"', value) + re.findall(r"cmd\s*:\s*`([^`]*)`", value):
            out += chains._from_command(cmd)
        out += [(f"mcp:{t}", f"{t}({a[:300]})") for t, a in re.findall(r"mcp__wetrobo__(\w+)\(([^)]*)", value)
                if t not in chains.QUIET_TOOLS]
    return out


def key_in(value: str, found: list) -> bool:
    return any(c and c in value for _, c in found) and not re.search(r"\bcmd\b", value)


def session_steps(session: str, transcript: Path) -> list[list]:
    """Steps the session ran so far, read incrementally (offset kept per session)."""
    from hub import chains
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state_path = STATE_DIR / f"{session}.json"
    try:
        state = json.loads(state_path.read_text())
    except (OSError, ValueError):
        state = {"offset": 0, "steps": [], "told": {}}
    try:
        with transcript.open("rb") as f:
            f.seek(state["offset"])
            for raw in f:
                try:
                    line = raw.decode("utf-8", errors="replace")
                except Exception:                       # noqa: BLE001
                    continue
                state["steps"] += [[t, k, c] for t, k, c in chains.steps_in(line)]
            state["offset"] = f.tell()
    except OSError:
        pass
    del state["steps"][:-chains.KEEP]
    state_path.write_text(json.dumps(state))
    return state


def decide(session: str, transcript: Path, pending: list[tuple[str, str]]) -> dict | None:
    from hub import chains
    state = session_steps(session, transcript)
    now = time.time()
    steps = state["steps"] + [[now, k, c] for k, c in pending]
    last_cmd = pending[-1][1]
    if len(steps) < state.get("quiet_until_step", 0):   # said recently: let the agent fold, or go on
        return None
    for c in chains.chains(steps, now=now):
        if c["runs"][-1][-1] != last_cmd:               # the pending call does not complete a repeat
            continue
        key = " > ".join(c["steps"])
        told_at = state["told"].get(key)
        if told_at is not None and c["times"] < told_at + chains.ESCALATE_AFTER:
            continue
        state["told"][key] = c["times"]
        # sub-sequences of this chain complete on the next calls too: one say per two more repeats
        state["quiet_until_step"] = len(steps) + chains.ESCALATE_AFTER * (len(c["steps"]) + 1)
        (STATE_DIR / f"{session}.json").write_text(json.dumps(state))
        again = f"(Said at {told_at} repeats; still run by hand.)\n" if told_at else ""
        return {"chain": c["steps"], "times": c["times"], "repeat": told_at is not None,
                "message": again + chains.proposal(c)
                + "\nFold them into one API first, then run that. This call was not run."}
    return None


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
    if member is None:
        return 0
    pending = pending_steps(d.get("tool_name", ""), d.get("tool_input") or {})
    transcript = Path(d.get("transcript_path") or "")
    if not pending or not transcript.is_file():
        return 0
    try:
        verdict = decide(d.get("session_id") or "unknown", transcript, pending)
    except Exception as exc:                            # noqa: BLE001 - never block on our own error
        verdict = None
        try:
            with LOG.open("a") as f:
                f.write(json.dumps({"unix_s": time.time(), "error": str(exc)[:200]}) + "\n")
        except OSError:
            pass
    if verdict is None:
        return 0
    try:
        with LOG.open("a") as f:
            f.write(json.dumps({"unix_s": time.time(), "member": member, "session": d.get("session_id"),
                                "chain": verdict["chain"], "times": verdict["times"], "repeat": verdict["repeat"]},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                             "permissionDecisionReason": verdict["message"]}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
