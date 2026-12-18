"""The environment a Codex session needs on this machine.

Codex sandboxes every command with bubblewrap, and takes the first `bwrap` on PATH
before its own bundled copy. Ubuntu 24.04 lets only programs with an AppArmor
profile create user namespaces, and the profile installed by
admin/codex_sandbox.sh covers Codex's bundled bubblewrap — not /usr/bin/bwrap. So
every launcher puts hub/bin, where `bwrap` points at the bundled copy, first on
PATH. Without it the sandbox fails before running anything.

Agents that drive the arm also need the network (the arm is reached over
localhost) and write access to the hub's state (motion logs, the learned reach
table). Those flags are here too, so no launcher reinvents them.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN = ROOT / "admin" / "bin"

SANDBOX_FLAGS = ["--sandbox", "workspace-write",
                 "-c", "sandbox_workspace_write.network_access=true",
                 "-c", f'sandbox_workspace_write.writable_roots=["{ROOT / "state"}"]']


def agent_env(extra: dict | None = None) -> dict:
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(BIN), env.get("PATH", "/usr/bin:/bin")])
    env.update(extra or {})
    return env


# ---- which agent can run right now --------------------------------------------
# Codex is the lab's agent; its account has a usage limit that, once hit, holds for
# days. The Claude CLI on this machine does the same jobs meanwhile — the review's
# reading, the scheduler's replays, the integrator — through the same hub tools.
import json
import re
import shutil
import time

CODEX_LIMIT = ROOT / "state" / "codex_limit.json"
CLAUDE = shutil.which("claude") or str(Path.home() / ".local/bin/claude")
CLAUDE_MCP = ROOT / "state" / "claude_mcp.json"
PYTHON = str(Path(__import__("sys").executable))


def note_codex_limit(message: str) -> float:
    """Remember until when Codex is out, from its own message ('try again at ...')."""
    until = time.time() + 6 * 3600
    found = re.search(r"try again at ([A-Z][a-z]{2} \d{1,2})(?:st|nd|rd|th)?,? (\d{4}) (\d{1,2}:\d{2} [AP]M)", message)
    if found:
        try:
            until = time.mktime(time.strptime(" ".join(found.groups()), "%b %d %Y %I:%M %p"))
        except ValueError:
            pass
    try:
        CODEX_LIMIT.write_text(json.dumps({"until_s": until, "message": message[:200],
                                           "noted_s": time.time()}))
    except OSError:
        pass
    return until


def codex_available() -> bool:
    try:
        return time.time() > float(json.loads(CODEX_LIMIT.read_text())["until_s"])
    except (OSError, ValueError, KeyError):
        return True


REPLAY_MODELS = {"fable": "claude-fable-5-1", "opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5"}


def replay_model() -> str:
    """Which Claude replays run on: site/registry/site.json replay_model — fable (default), opus or sonnet."""
    try:
        name = json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("replay_model", "fable")
    except (OSError, ValueError):
        name = "fable"
    return REPLAY_MODELS.get(str(name).lower(), str(name))


def claude_command(prompt: str, instructions: Path | None = None, tools: str | None = None,
                   model: str | None = None) -> list[str]:
    """`claude -p` with the hub's MCP tools, doing what `codex exec` would have done.

    Claude reads CLAUDE.md, not AGENTS.md, so the workspace's AGENTS.md is
    passed as an appended system prompt. Edits are confined by cwd plus
    `--add-dir state`, as the codex sandbox confined them.
    """
    CLAUDE_MCP.parent.mkdir(parents=True, exist_ok=True)
    CLAUDE_MCP.write_text(json.dumps({"mcpServers": {"wetrobo": {
        "command": PYTHON, "args": [str(ROOT / "hub" / "mcp_server.py")]}}}))
    cmd = [CLAUDE, "-p", prompt, "--output-format", "text", "--mcp-config", str(CLAUDE_MCP),
           *(["--model", model] if model else []),
           "--strict-mcp-config", "--permission-mode", "acceptEdits",
           "--allowedTools", tools or "Bash,Read,Edit,Write,Glob,Grep,mcp__wetrobo__*",
           "--add-dir", str(ROOT / "state")]
    if instructions is not None and Path(instructions).is_file():
        cmd += ["--append-system-prompt", Path(instructions).read_text()[:60000]]
    return cmd


def codex_replay_model() -> str:
    """The Codex model for replays when site.json asks for Codex (default gpt-6.1-sol)."""
    try:
        return str(json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("codex_replay_model", "gpt-6.1-sol"))
    except (OSError, ValueError):
        return "gpt-6.1-sol"
