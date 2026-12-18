"""The hub's agent hooks, for anyone with a copy of this repository — no robot needed.

Two hooks run before a coding agent's tool call (hub/dup_hook.py, hub/chain_hook.py):

  * before a new script is written, the first looks in the index of everything already callable here
    (hub/apis.py: the hub's tools and modules, every unit under api/) and, if something already does the job,
    stops the write and says what to call instead. Code that imports or calls what was found goes through.
  * before the same steps are run by hand a third time, the second says they belong in one API.

On the lab's bench they are installed in every member's workspace at login (hub/workspace.write_codex_hooks).
With a clone of the repository:

    python3 hub/hooks.py install              # for Codex and Claude Code, in this repository
    python3 hub/hooks.py install --dir ~/my-project --name ada
    python3 hub/hooks.py try capture every camera and save one combined image
    python3 hub/hooks.py trust                # Codex: trust this folder and these hooks (see below)
    python3 hub/hooks.py status
    python3 hub/hooks.py remove

Codex runs a project's hooks only when the folder is trusted and each hook's exact content has been trusted
(~/.codex/config.toml, hooks.state); `codex exec` never asks, so without `trust` the hooks are silently off.
On the bench this is done at every login (hub/workspace.trust_codex_hooks). Claude Code needs nothing more.

`install` writes <dir>/.codex/hooks.json and adds the same hook to
<dir>/.claude/settings.json; both call this copy of the hub with this Python (3.10 or newer, standard library
only). `try` shows what the first hook would answer to a new script with that purpose. Decisions are logged in
state/dup_hook.jsonl and state/chain_hook.jsonl.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
MARK = "hub/dup_hook.py"


def _commands(name: str) -> tuple[str, str]:
    return (f"{sys.executable} {ROOT / 'hub' / 'dup_hook.py'} {name}", f"{sys.executable} {ROOT / 'hub' / 'chain_hook.py'} {name}")


def install(folder: Path, name: str = "reader") -> dict:
    """Codex: <folder>/.codex/hooks.json (both hooks). Claude Code: the first hook in <folder>/.claude/settings.json,
    beside whatever is already there."""
    dup, chain = _commands(name)
    codex = folder / ".codex" / "hooks.json"
    codex.parent.mkdir(parents=True, exist_ok=True)
    codex.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
        {"type": "command", "command": dup, "timeout": 30, "statusMessage": "WetRobo: looking for an existing API"},
        {"type": "command", "command": chain, "timeout": 30, "statusMessage": "WetRobo: checking for repeated steps"}]}]}},
        indent=2) + "\n")
    claude = folder / ".claude" / "settings.json"
    claude.parent.mkdir(parents=True, exist_ok=True)
    try:
        settings = json.loads(claude.read_text())
    except (OSError, ValueError):
        settings = {}
    claude.write_text(json.dumps(with_claude_hook(settings, dup), indent=2) + "\n")
    (ROOT / "state").mkdir(exist_ok=True)
    return {"codex": str(codex), "claude_code": str(claude), "as": name,
            "next": "for Codex, run `python3 hub/hooks.py trust --dir <that folder>` once (Codex runs no project hook "
                    "until the folder and the hook are trusted); then start codex or claude there and ask for a script. "
                    "`python3 hub/hooks.py try <purpose>` shows what the hook finds without an agent"}


def with_claude_hook(settings: dict, command: str) -> dict:
    """Claude Code settings with this hub's "this already exists" hook in them, beside whatever else is there."""
    before = settings.setdefault("hooks", {}).setdefault("PreToolUse", [])
    before[:] = [h for h in before if MARK not in json.dumps(h)]
    before.append({"matcher": "Write|Bash", "hooks": [{"type": "command", "command": command, "timeout": 30}]})
    return settings


PROMPT_MARK = "hub/notice.py"


def with_claude_prompt_hook(settings: dict, command: str) -> dict:
    """Claude Code settings with the hub's "the lab already has this" hint on every prompt (hub/notice.py)."""
    on_prompt = settings.setdefault("hooks", {}).setdefault("UserPromptSubmit", [])
    on_prompt[:] = [h for h in on_prompt if PROMPT_MARK not in json.dumps(h)]
    on_prompt.append({"hooks": [{"type": "command", "command": command, "timeout": 15}]})
    return settings


def with_claude_post_hook(settings: dict, command: str) -> dict:
    """Claude Code settings with the hub's note after a tool call that used a unit changed by a look back."""
    after = settings.setdefault("hooks", {}).setdefault("PostToolUse", [])
    after[:] = [h for h in after if PROMPT_MARK not in json.dumps(h)]
    after.append({"matcher": "*", "hooks": [{"type": "command", "command": command, "timeout": 15}]})
    return settings


STOP_MARK = "hub/reflect.py"


def with_claude_stop_hook(settings: dict, command: str) -> dict:
    """Claude Code settings with the hub's "look back before you stop" after a finished task (hub/reflect.py)."""
    on_stop = settings.setdefault("hooks", {}).setdefault("Stop", [])
    on_stop[:] = [h for h in on_stop if STOP_MARK not in json.dumps(h)]
    on_stop.append({"hooks": [{"type": "command", "command": command, "timeout": 15}]})
    return settings


def remove(folder: Path) -> dict:
    out = {}
    codex = folder / ".codex" / "hooks.json"
    if codex.is_file() and MARK in codex.read_text():
        codex.unlink()
        out["codex"] = "removed"
    claude = folder / ".claude" / "settings.json"
    if claude.is_file():
        settings = json.loads(claude.read_text())
        hooks = settings.get("hooks", {}).get("PreToolUse", [])
        kept = [h for h in hooks if MARK not in json.dumps(h)]
        if len(kept) != len(hooks):
            settings["hooks"]["PreToolUse"] = kept
            claude.write_text(json.dumps(settings, indent=2) + "\n")
            out["claude_code"] = "removed"
    return out or {"note": "no hook of this hub was installed there"}


def status(folder: Path) -> dict:
    codex, claude = folder / ".codex" / "hooks.json", folder / ".claude" / "settings.json"
    from hub import apis
    index = apis.build()
    kinds: dict[str, int] = {}
    for entry in index:
        kinds[entry["kind"]] = kinds.get(entry["kind"], 0) + 1
    return {"codex": codex.is_file() and MARK in codex.read_text(),
            "claude_code": claude.is_file() and MARK in claude.read_text(), "index": kinds}


def attempt(purpose: str, name: str = "reader") -> dict:
    """What the first hook answers to a new script with this purpose (its docstring is the purpose)."""
    from hub import dup_hook
    slug = "_".join(purpose.lower().split()[:4]) or "new_script"
    source = f'"""{purpose}"""\n\n\ndef main():\n    pass\n'
    verdict = dup_hook.decide(f"{slug}.py", source, name)
    return {"decision": verdict["decision"], "already_there": verdict.get("hits", []),
            "said_to_the_agent": verdict.get("message") or verdict.get("why")}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for cmd in ("install", "remove", "status", "trust"):
        s = sub.add_parser(cmd)
        s.add_argument("--dir", type=Path, default=ROOT)
        if cmd == "install":
            s.add_argument("--name", default="reader", help="who you are in the hook's log")
    t = sub.add_parser("try")
    t.add_argument("purpose", nargs="+")
    a = p.parse_args()
    if a.cmd == "install":
        out = install(a.dir.expanduser().resolve(), a.name)
    elif a.cmd == "remove":
        out = remove(a.dir.expanduser().resolve())
    elif a.cmd == "trust":
        from hub import workspace
        out = workspace.trust_codex_hooks(a.dir.expanduser().resolve())
    elif a.cmd == "status":
        out = status(a.dir.expanduser().resolve())
    else:
        out = attempt(" ".join(a.purpose))
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
