"""Who is acting, decided by the machine rather than by what anyone types.

Three cases, in order of how much they can be trusted:

* a member with their own Unix account — the account is the identity;
* a member who came in over SSH on the shared account — their key's forced
  command exported WETROBO_MEMBER, which is as good as the key;
* a process started inside a member's workspace on the operator's account (a Codex
  app or remote-control session opened on workspaces/<member>/work) — the workspace
  is the identity, because Codex does not pass WETROBO_MEMBER on to the MCP server
  it starts, and without this such a session silently had the operator's powers;
* the operator at this machine — no member name at all.

Lease tokens live with the identity that took them, under that identity's own
home: one member's script can never pick up another's lease, and on separate
accounts nobody else can even read the file.
"""
from __future__ import annotations

import os
import pwd
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def operator_uid() -> int:
    return ROOT.stat().st_uid


def operator_member() -> str:
    """The member name the operator's own work is kept under when none is named: site/registry/site.json
    "operator_member", else the account that owns the hub (what admin/site/new_site.sh opens the first workspace
    as)."""
    from hub import registry
    return registry.site().get("operator_member") or pwd.getpwuid(operator_uid()).pw_name


def current_member() -> str:
    """The member acting, or "" for the operator."""
    named = os.environ.get("WETROBO_MEMBER", "").strip()
    if named:
        return named
    if os.getuid() != operator_uid():
        return pwd.getpwuid(os.getuid()).pw_name
    return workspace_member(Path.cwd())


def workspace_member(path: Path) -> str:
    """The member whose workspace this path is in, or ""."""
    try:
        rel = path.resolve().relative_to(ROOT / "workspaces")
    except (ValueError, OSError):
        return ""
    return rel.parts[0] if rel.parts else ""


def token_path(arm: str, who: str | None = None) -> Path:
    who = current_member() if who is None else who
    return Path.home() / ".wetrobo" / "tokens" / (who or "operator") / f"{arm}.token"


def save_token(arm: str, token: str, who: str | None = None) -> Path:
    path = token_path(arm, who)
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(token)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


def load_token(arm: str, who: str | None = None) -> str | None:
    """The caller's own token: from the environment a launcher set, else their file."""
    from_env = os.environ.get("WETROBO_LEASE_TOKEN", "").strip()
    if from_env and os.environ.get("WETROBO_ARM", arm) == arm:
        return from_env
    path = token_path(arm, who)
    return path.read_text().strip() if path.is_file() else None


def forget_token(arm: str, who: str | None = None) -> None:
    token_path(arm, who).unlink(missing_ok=True)
