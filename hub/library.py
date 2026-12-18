"""What the lab keeps when something works: the code, the prompt, and the skill.

A task that survives replay is worth more than a line in a table. What made it work
was a particular patch, a particular way of asking, and a handful of numbers
measured on this bench. All three are captured at submission, kept together, and
handed to the next member as part of their starting point.

A record is a directory under `api/tasks/proven/<task>/`:

    SKILL.md      how to do this task, written for whoever comes next
    code.patch    the member's commit, applied against the kit's main
    prompt.md     what was actually asked, and what the agent answered
    task.json     the definition the scheduler replays, plus the certification
    trials.json   the measured end state of every clean replay

`SKILL.md` is generated with the measurements already filled in, and the member is
expected to edit it before submitting — it is the one part a person writes.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROVEN = ROOT / "api" / "tasks" / "proven"


def git(args: list[str], cwd: Path, check: bool = False) -> str:
    result = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                            text=True, check=check)
    return result.stdout


def session_prompt(workspace: Path, since_s: float = 48 * 3600) -> dict:
    """The instruction an agent was actually given, taken from its own session file.

    Nobody should have to paste their prompt in by hand to have it kept. Codex
    records every session with the directory it ran in, so the session that worked
    in this workspace is findable, and its first instruction is the prompt.
    """
    sessions = Path.home() / ".codex" / "sessions"
    if not sessions.is_dir():
        return {}
    cutoff = time.time() - since_s
    best = None
    for path in sessions.rglob("*.jsonl"):
        try:
            if path.stat().st_mtime < cutoff:
                continue
            with path.open() as handle:
                meta = json.loads(handle.readline()).get("payload", {})
        except (OSError, json.JSONDecodeError):
            continue
        if str(workspace) not in (meta.get("cwd") or ""):
            continue
        if best is None or path.stat().st_mtime > best[0].stat().st_mtime:
            best = (path, meta)
    if not best:
        return {}

    path, meta = best
    instruction = ""
    with path.open() as handle:
        for line in handle:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = record.get("payload", {})
            if payload.get("type") == "message" and payload.get("role") == "user":
                content = payload.get("content")
                if isinstance(content, list):
                    instruction = " ".join(c.get("text", "") for c in content
                                           if isinstance(c, dict))
                else:
                    instruction = str(content or "")
                if instruction.strip():
                    break
    return {"session_id": meta.get("id", ""), "session_file": str(path),
            "instruction": instruction.strip()}


def capture(workspace: Path, task: str, base: str = "main") -> dict:
    """Everything about how this task came to work, taken from the workspace."""
    merge_base = git(["merge-base", base, "HEAD"], workspace).strip() or base
    patch = git(["diff", f"{merge_base}..HEAD"], workspace)
    log = git(["log", f"{merge_base}..HEAD", "--pretty=format:%h %s"], workspace)
    prompt_path = next((workspace / name for name in
                        (f"prompts/{task}.md", "PROMPT.md", f"{task}.prompt.md")
                        if (workspace / name).is_file()), None)
    skill_path = next((p for p in [*sorted(workspace.glob(f"*/{task}/SKILL.md")),
                                    *(workspace / name for name in (f"SKILL-{task}.md", "SKILL.md"))]
                       if p.is_file()), None)
    prompt_text = prompt_path.read_text() if prompt_path else ""
    session = {}
    if not prompt_text:
        session = session_prompt(workspace)
        if session.get("instruction"):
            prompt_text = (f"# What was asked\n\n{session['instruction']}\n\n"
                           f"_Taken from the agent's own session "
                           f"{session.get('session_id', '')}; nobody typed this twice._\n")
    return {"patch": patch, "commits": log, "session": session,
            "prompt": prompt_text,
            "prompt_path": str(prompt_path) if prompt_path else "",
            "skill": skill_path.read_text() if skill_path else "",
            "skill_path": str(skill_path) if skill_path else ""}


def skill_skeleton(task: str, definition: dict, evidence: list[dict],
                   author: str) -> str:
    """A SKILL.md with this bench's measured numbers already in it."""
    rose = [e.get("rose_mm") for e in evidence if e.get("rose_mm") is not None]
    returned = [e.get("returned_mm") for e in evidence if e.get("returned_mm") is not None]
    lines = [
        f"# {task}", "",
        definition.get("summary", "").strip() or "What this task does, in one line.", "",
        "## Before you start", "",
        "- Take a lease on the arm (`acquire_arm`) — it will not move without one.",
        "- Return to the zero pose first: `Arm(\"arm1\").go_zero()`.",
        "- Use displacement commands in metres. Do not set joint angles or gains.", "",
        "## How to do it", "",
        "1. ", "2. ", "3. ", "",
        "## What it looked like when it worked", "",
    ]
    if rose:
        lines.append(f"- end-effector rose {min(rose):.1f}–{max(rose):.1f} mm")
    if returned:
        lines.append(f"- returned within {max(returned):.1f} mm of where it started")
    lines += [
        f"- certified from {len(evidence)} clean replay(s) on this bench",
        "", "## Fast start in a new place", "",
        "The shortest path from a fresh start somewhere else to the task done: ordered",
        "steps, what to measure or check at each, and how long each took.",
        "", "1. ", "2. ", "3. ", "",
        "## What depends on this bench", "",
        "Anything this relies on that another lab or another day may not have: camera",
        "positions, a fixed tray, lighting, this arm's reach, an object that never moved.",
        "", "- ", "",
        "## What to re-measure when the setup changes", "",
        "What the next person should measure or re-detect before running this anywhere",
        "else — and how. Positions come from perception at run time, never from here.",
        "", "- ", "",
        "_Certified on one bench so far: that shows it reproduces there, not that it "
        "transfers._",
        "", "## What goes wrong", "",
        "- ", "", f"_First made to work by {author}. Edit this before submitting: the "
        f"numbers come from the hub, the judgement has to come from you._", ""]
    return "\n".join(lines)


def store(task: str, record: dict) -> Path:
    """Write one proven record, replacing whatever was there for this task."""
    directory = PROVEN / task
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "task.json").write_text(json.dumps(record["task"], indent=2) + "\n")
    (directory / "trials.json").write_text(json.dumps(record["trials"], indent=2) + "\n")
    if record.get("patch"):
        (directory / "code.patch").write_text(record["patch"])
    if record.get("prompt"):
        (directory / "prompt.md").write_text(record["prompt"])
    (directory / "SKILL.md").write_text(record["skill"])

    index = {"updated_s": time.time(), "tasks": []}
    for path in sorted(PROVEN.glob("*/task.json")):
        data = json.loads(path.read_text())
        index["tasks"].append({
            "task": path.parent.name,
            "summary": data.get("definition", {}).get("summary", ""),
            "claimed_by": data.get("claimed_by", ""),
            "clean_successes": data.get("certified_by", {}).get("clean_successes"),
            "has_code": (path.parent / "code.patch").is_file(),
            "has_prompt": (path.parent / "prompt.md").is_file()})
    (PROVEN / "INDEX.json").write_text(json.dumps(index, indent=2) + "\n")
    return directory


def listing() -> dict:
    """What the lab has proven, for a person or an agent to browse."""
    index_path = PROVEN / "INDEX.json"
    if not index_path.is_file():
        return {"tasks": [], "note": "nothing has survived replay yet"}
    index = json.loads(index_path.read_text())
    return {**index, "where": str(PROVEN),
            "note": "each task directory holds SKILL.md, the code patch, the prompt "
                    "that produced it, and the measured end state of every clean replay"}


def read(task: str) -> dict:
    directory = PROVEN / task
    if not directory.is_dir():
        return {"error": f"{task} is not in the library yet"}
    out = {"task": task}
    for name, key in (("SKILL.md", "skill"), ("prompt.md", "prompt"),
                      ("code.patch", "patch")):
        path = directory / name
        if path.is_file():
            out[key] = path.read_text()
    for name, key in (("task.json", "definition"), ("trials.json", "trials")):
        path = directory / name
        if path.is_file():
            out[key] = json.loads(path.read_text())
    return out
