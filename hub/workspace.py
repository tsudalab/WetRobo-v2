"""A private working copy per member, and a starting point that gets better.

Two things people need that pull in opposite directions. While someone is working,
their half-finished edits should be nobody else's problem — so each member gets
their own git worktree on their own branch, and nothing they write is visible to
the lab until they submit it. But a member starting today should not start where
the first member started months ago — so the environment they are handed carries
every task the hub has certified, as working code and as the parameters that made
it work.

That is the whole shape: private while you work, shared once it is proven.

    python3 hub/workspace.py open   --member member_k
    python3 hub/workspace.py submit --member member_k --task petri_lid
    python3 hub/workspace.py adopt  --task petri_lid        # after certification
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import notes, taskqueue as queue  # noqa: E402

WORKSPACES = ROOT / "workspaces"
PROVEN = ROOT / "api" / "tasks" / "proven"           # what every new member starts with
SHARED = ROOT / "api"              # the common tree, api/<area>/<unit>/ (hub/apitree.py): a workspace is a working copy of it


def git(args: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess:
    # safe.directory: a member with an account of their own owns their ~/wetrobo, and git refuses a repository
    # another user owns ("detected dubious ownership"). release_arm calls this with check=False, so for every
    # such member `git status` came back empty, the auto-save before sharing never happened, and nothing they
    # had not committed themselves was ever offered to the common tree (found 2026-12-15).
    return subprocess.run(["git", "-c", f"safe.directory={cwd}", *args], cwd=str(cwd), capture_output=True,
                          text=True, check=check)


def fresh_tree(path: Path, branch: str = "main") -> subprocess.CompletedProcess:
    """A new git repository at path: a working copy of the common tree (hub/commontree.seed), on a branch
    of the member's own; no kit.

    The folder may already exist: admin/add_member.sh creates a member's ~/wetrobo empty,
    with the permissions the hub needs to read it, before their first login. An empty
    folder is seeded like a new one; one that already holds files keeps them and only
    becomes a repository (the common tree is not copied over someone's work)."""
    path.mkdir(parents=True, exist_ok=True)
    if SHARED.is_dir() and not any(path.iterdir()):
        if SHARED == ROOT / "api" and (ROOT / ".git").exists():
            from hub import commontree
            commontree.seed(path, ROOT)
        else:                                           # a hub that is not a repository (a test tree)
            shutil.copytree(SHARED, path, dirs_exist_ok=True)
    for step in (["init", "-q", "-b", branch], ["add", "-A"],
                 ["-c", "user.name=hub", "-c", "user.email=hub@localhost", "commit", "-q",
                  "--allow-empty", "-m", "Start from the common tree"]):
        result = subprocess.run(["git", *step], cwd=str(path), capture_output=True, text=True, check=False)
        if result.returncode != 0:
            return result
    return result


def ensure_codex_config(python: str, hub_root: Path = ROOT) -> str:
    """Keep this account's Codex pointed at the hub, with the hub's tools allowed.

    Codex asks for approval on every MCP tool call unless told otherwise, and a
    non-interactive session cannot answer, so every hub call failed there. The hub
    enforces its own permissions — leases, identity, operator-only directives — and
    a stop that waits for a click is worse than none, so the hub's tools are
    approved here. Only the wetrobo block is touched; everything else in the file
    is the member's own.
    """
    import os
    home = Path(os.path.expanduser("~")) / ".codex"
    home.mkdir(mode=0o700, exist_ok=True)
    config = home / "config.toml"
    text = config.read_text() if config.is_file() else ""
    block = (f'[mcp_servers.wetrobo]\ndefault_tools_approval_mode = "approve"\n'
             f'command = "{python}"\nargs = ["{hub_root / "hub/mcp_server.py"}"]\n')
    if "[mcp_servers.wetrobo]" not in text:
        config.write_text(text.rstrip("\n") + ("\n\n" if text else "") + block)
        return "added"
    start = text.index("[mcp_servers.wetrobo]")
    end = text.find("\n[", start + 1)
    section = text[start:] if end < 0 else text[start:end]
    if "default_tools_approval_mode" in section:
        return "unchanged"
    patched = section.replace("[mcp_servers.wetrobo]\n",
                              '[mcp_servers.wetrobo]\ndefault_tools_approval_mode = "approve"\n', 1)
    config.write_text(text.replace(section, patched, 1))
    return "updated"


HUB_HOOKS = ("hub/dup_hook.py", "hub/chain_hook.py", "hub/notice.py", "hub/reflect.py")


def _codex_home() -> Path:
    import os
    return Path(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"))


def _real_codex() -> str | None:
    """The Codex program itself, not the hub's bin/codex wrapper (which would move it into the workspace)."""
    import os
    wrapper = (ROOT / "bin" / "codex").resolve()
    for candidate in ("/usr/local/bin/codex", os.path.expanduser("~/.local/bin/codex")):
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK) and path.resolve() != wrapper:
            return str(path)
    return None


def _is_hub_owner() -> bool:
    """This process runs as the account that owns the hub (the operator, or the hub's own services)."""
    import os
    try:
        return os.getuid() == ROOT.stat().st_uid
    except OSError:
        return False


def trust_codex_hooks(workspace: Path, timeout_s: float = 30.0) -> dict:
    """Make Codex actually run the hub's hooks in this member's workspace.

    Codex runs a project's .codex/hooks.json only when (1) the folder is trusted and (2) each hook's exact
    content has been trusted: ~/.codex/config.toml [hooks.state."<file>:pre_tool_use:<i>:<j>"] trusted_hash.
    Neither is asked for in `codex exec`, and the trust question in the interactive Codex is easy to dismiss.
    Found on firstbench, 2026-12-02: the hooks had been installed in every workspace since October and no member's
    session had ever run one (state/dup_hook.jsonl held only the hub's own experiment); with both trusted the
    same hook ran at once.

    Here, as the member at login: the folder is trusted unless the member marked it untrusted (then nothing is
    changed and that is reported), and then Codex itself is asked (`codex app-server`, hooks/list) which hooks
    it sees there and the hash of each, and only the hub's own hooks (HUB_HOOKS, in the workspace's
    .codex/hooks.json) are trusted, at that hash. A hook the member added is left to them. When the hub changes
    a hook, its hash changes and Codex stops running it until the next login trusts it again."""
    import json as _json
    import re as _re
    import select
    import subprocess
    import time as _time
    workspace = Path(workspace).resolve()
    out: dict = {"workspace": str(workspace)}
    codex = _real_codex()
    if codex is None:
        return {**out, "trusted": [], "note": "Codex is not installed for this account"}
    config = _codex_home() / "config.toml"
    config.parent.mkdir(mode=0o700, exist_ok=True)
    text = config.read_text() if config.is_file() else ""
    header = f'[projects."{workspace}"]'
    if header in text:
        section = text[text.index(header):].split("\n[", 1)[0]
        level = _re.search(r'trust_level\s*=\s*"(\w+)"', section)
        if level and level.group(1) != "trusted":
            return {**out, "trusted": [], "note": f"the member marked this folder {level.group(1)}; left as it is"}
        if not level:
            config.write_text(text.replace(header, header + '\ntrust_level = "trusted"', 1))
            out["folder"] = "trusted now"
    else:
        config.write_text(text.rstrip("\n") + ("\n\n" if text else "") + header + '\ntrust_level = "trusted"\n')
        out["folder"] = "trusted now"
    out.setdefault("folder", "already trusted")
    own = str(workspace / ".codex" / "hooks.json")
    proc = subprocess.Popen([codex, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, cwd=str(workspace))
    deadline = _time.monotonic() + timeout_s

    def call(ident: int, method: str, params: dict) -> dict:
        proc.stdin.write(_json.dumps({"id": ident, "method": method, "params": params}) + "\n")
        proc.stdin.flush()
        while _time.monotonic() < deadline:
            if select.select([proc.stdout], [], [], 0.5)[0]:
                line = proc.stdout.readline()
                if not line:
                    break
                try:
                    message = _json.loads(line)
                except ValueError:
                    continue
                if message.get("id") == ident:
                    if "error" in message:
                        raise RuntimeError(f"{method}: {message['error']}")
                    return message.get("result") or {}
        raise TimeoutError(f"Codex did not answer {method} within {timeout_s:.0f} s")
    try:
        call(1, "initialize", {"clientInfo": {"name": "wetrobo-hub", "title": "WetRobo hub", "version": "1"}})
        proc.stdin.write(_json.dumps({"method": "initialized"}) + "\n")
        proc.stdin.flush()
        listed = call(2, "hooks/list", {"cwds": [str(workspace)]})
        hooks = [h for entry in listed.get("data") or [] for h in entry.get("hooks") or []]
        ours = [h for h in hooks if h.get("sourcePath") == own and any(m in (h.get("command") or "") for m in HUB_HOOKS)]
        wanted = {h["key"]: {"trusted_hash": h["currentHash"]} for h in ours
                  if h.get("trustStatus") != "trusted" and h.get("currentHash")}
        if wanted:
            call(3, "config/value/write", {"keyPath": "hooks.state", "value": wanted, "mergeStrategy": "upsert"})
        out.update(seen=len(ours), trusted=sorted(wanted), already=len(ours) - len(wanted))
        if not ours:
            out["note"] = "Codex lists none of the hub's hooks in this workspace (is .codex/hooks.json there?)"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    return out


CODEX_DOC_DEFAULT_BYTES = 32768        # what Codex reads of a project's AGENTS.md unless told otherwise
CODEX_DOC_MIN_BYTES = 262144


def codex_reads_instructions(workspace: Path, timeout_s: float = 30.0) -> dict:
    """Make Codex read the whole of the workspace's AGENTS.md.

    Codex reads a project's instructions only up to project_doc_max_bytes (32 KiB unless set) and drops the
    rest. The hub's AGENTS.md had grown to 125 KB: on firstbench, 2026-12-02, everything after the middle of
    "Everything you write is shared" — this robot's arms and cameras, the arm's API, the hub's tools, the skills,
    what the lab knows — had never reached a Codex session. The setting is raised here, as the member, to at least
    CODEX_DOC_MIN_BYTES (more if the file is larger), through Codex's own configuration call so the top-level key
    lands where TOML needs it; a larger value the member set is left alone."""
    import json as _json
    import re as _re
    import select
    import subprocess
    import time as _time
    size = sum(p.stat().st_size for p in (Path(workspace) / "AGENTS.md", Path(workspace) / "AGENTS.override.md") if p.is_file())
    want = max(CODEX_DOC_MIN_BYTES, ((size * 2) // 65536 + 1) * 65536)
    config = _codex_home() / "config.toml"
    text = config.read_text() if config.is_file() else ""
    top = text.split("\n[", 1)[0]
    found = _re.search(r"(?m)^project_doc_max_bytes\s*=\s*(\d+)", top)
    now = int(found.group(1)) if found else CODEX_DOC_DEFAULT_BYTES
    if now >= want:
        return {"project_doc_max_bytes": now, "agents_md_bytes": size, "changed": False}
    codex = _real_codex()
    if codex is None:
        return {"changed": False, "note": "Codex is not installed for this account"}
    proc = subprocess.Popen([codex, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, cwd=str(workspace))
    deadline = _time.monotonic() + timeout_s
    try:
        for ident, method, params in ((1, "initialize", {"clientInfo": {"name": "wetrobo-hub", "title": "WetRobo hub",
                                                                        "version": "1"}}),
                                      (2, "config/value/write", {"keyPath": "project_doc_max_bytes", "value": want,
                                                                 "mergeStrategy": "replace"})):
            proc.stdin.write(_json.dumps({"id": ident, "method": method, "params": params}) + "\n")
            proc.stdin.flush()
            while _time.monotonic() < deadline:
                if select.select([proc.stdout], [], [], 0.5)[0]:
                    message = _json.loads(proc.stdout.readline() or "{}")
                    if message.get("id") == ident:
                        if "error" in message:
                            raise RuntimeError(f"{method}: {message['error']}")
                        break
            else:
                raise TimeoutError(f"Codex did not answer {method}")
            if ident == 1:
                proc.stdin.write(_json.dumps({"method": "initialized"}) + "\n")
                proc.stdin.flush()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    return {"project_doc_max_bytes": want, "was": now, "agents_md_bytes": size, "changed": True}


def codex_can_run_arms(workspace: Path, timeout_s: float = 30.0) -> dict:
    """Let the member's Codex move the arms from its sandbox: write the hub's motion records (state/motion, which
    hub.motion writes on every move, and state/learned) and reach the arms' servers over the local network.

    Codex runs commands with the workspace writable and the network closed. The arm's API writes a record of each
    move under the hub's state/ and talks to the arm servers over TCP, so a session could plan and look but not
    move (firstbench, 2026-12-02: a Codex session's first move failed on state/motion). Here, as the member at login,
    the two folders are added to sandbox_workspace_write.writable_roots (beside any the member listed) and
    network_access is turned on, through Codex's own configuration call."""
    import json as _json
    import re as _re
    import select
    import subprocess
    import time as _time
    # Codex's sandbox (bubblewrap) cannot hold a writable root whose path crosses a symlink: every command fails
    # before it starts. A copy of the hub whose state/ linked to the real one had written such roots here (firstbench,
    # 2026-12-15: all of the operator's Codex commands failed on a scratch copy's state/motion). So roots are kept by
    # their real paths, and another hub tree's records that are gone are dropped.
    wanted = [str((ROOT / "state" / name).resolve()) for name in ("motion", "learned")]
    config = _codex_home() / "config.toml"
    text = config.read_text() if config.is_file() else ""
    section = ""
    if "[sandbox_workspace_write]" in text:
        section = text.split("[sandbox_workspace_write]", 1)[1].split("\n[", 1)[0]
    roots = _re.search(r"(?ms)^writable_roots\s*=\s*\[(.*?)\]", section)
    have = _re.findall(r'"([^"]+)"', roots.group(1)) if roots else []
    network = _re.search(r"(?m)^network_access\s*=\s*true", section) is not None
    kept: list[str] = []
    for root in have:
        path = Path(root)
        if path.exists():
            root = str(path.resolve())
        elif path.parts[-2:] in (("state", "motion"), ("state", "learned")):
            continue                                     # a hub tree that no longer exists
        if root not in kept:
            kept.append(root)
    roots_all = kept + [r for r in wanted if r not in kept]
    writes = []
    if roots_all != have:
        writes.append(("sandbox_workspace_write.writable_roots", roots_all))
    if not network:
        writes.append(("sandbox_workspace_write.network_access", True))
    if not writes:
        return {"changed": False, "writable_roots": have, "network_access": True}
    codex = _real_codex()
    if codex is None:
        return {"changed": False, "note": "Codex is not installed for this account"}
    proc = subprocess.Popen([codex, "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, cwd=str(workspace))
    deadline = _time.monotonic() + timeout_s

    def call(ident: int, method: str, params: dict) -> None:
        proc.stdin.write(_json.dumps({"id": ident, "method": method, "params": params}) + "\n")
        proc.stdin.flush()
        while _time.monotonic() < deadline:
            if select.select([proc.stdout], [], [], 0.5)[0]:
                message = _json.loads(proc.stdout.readline() or "{}")
                if message.get("id") == ident:
                    if "error" in message:
                        raise RuntimeError(f"{method}: {message['error']}")
                    return
        raise TimeoutError(f"Codex did not answer {method}")
    try:
        call(1, "initialize", {"clientInfo": {"name": "wetrobo-hub", "title": "WetRobo hub", "version": "1"}})
        proc.stdin.write(_json.dumps({"method": "initialized"}) + "\n")
        proc.stdin.flush()
        for i, (key, value) in enumerate(writes, start=2):
            call(i, "config/value/write", {"keyPath": key, "value": value, "mergeStrategy": "replace"})
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
    return {"changed": True, "writable_roots": roots_all, "network_access": True}


GLOBAL_MARK = "<!-- wetrobo: managed by the hub at login; edits inside this block are replaced -->"


def ensure_global_instructions(member: str, workspace: Path) -> str:
    """A safety net that loads wherever Codex is started.

    The lab's instructions live in the member's workspace and load only when Codex
    starts there. Codex also reads ~/.codex/AGENTS.md in every session, from any
    folder, so that file tells the agent where the workspace is and to say so first
    if it is somewhere else — the mistake of starting in the home folder, on a laptop
    or from the app's folder picker then announces itself instead of silently missing
    the rules. Only the hub's block is replaced; anything else the member wrote stays.
    """
    import os
    path = Path(os.path.expanduser("~")) / ".codex" / "AGENTS.md"
    path.parent.mkdir(mode=0o700, exist_ok=True)
    block = (f"{GLOBAL_MARK}\n"
             f"You are working for WetRobo lab member {member}. Their workspace is {workspace}.\n"
             f"If the current directory is not inside it, say so in your first reply, before "
             f"anything else, and ask them to restart Codex there: `cd {workspace} && codex`. "
             f"The lab's instructions, its proven tasks and the arm's rules load only there. "
             f"The one exception is a paper of theirs under ~/papers/: that is where their papers live "
             f"(its AGENTS.md says how to work there).\n"
             f"{GLOBAL_MARK}\n")
    text = path.read_text() if path.is_file() else ""
    if GLOBAL_MARK in text:
        start = text.index(GLOBAL_MARK)
        end = text.index(GLOBAL_MARK, start + 1) + len(GLOBAL_MARK) + 1
        new = text[:start] + block + text[end:]
    else:
        new = (text.rstrip("\n") + "\n\n" if text else "") + block
    if new == text:
        return "unchanged"
    path.write_text(new)
    return "written"


def own_account(member: str) -> Path | None:
    """The member's home, if they have a Unix account of their own."""
    import pwd
    try:
        home = Path(pwd.getpwnam(member).pw_dir)
    except KeyError:
        return None
    return home if home.is_dir() and member != pwd.getpwuid(ROOT.stat().st_uid).pw_name else None


def workspace_dir(member: str) -> Path:
    """A member with their own account works in their home; otherwise under the hub."""
    if not member.replace("_", "").replace("-", "").isalnum():
        raise ValueError(f"member names are plain words; {member!r} is not one")
    home = own_account(member)
    return home / "wetrobo" if home else WORKSPACES / member / "work"


def proven_tasks() -> list[dict]:
    """Everything the hub has certified, newest first."""
    return [t for t in queue.board() if t["status"] == "certified"]


def open_workspace(member: str) -> dict:
    """Give this member their own branch and worktree, carrying what is proven."""
    path = workspace_dir(member)
    branch = f"work/{member}"
    if (path / ".git").exists():
        return {"member": member, "workspace": str(path), "branch": branch,
                "created": False, "note": "already yours; nobody else sees it until you submit"}
    # A folder without a repository (made empty at account creation) is set up now: without
    # git a member could not commit, and so could not ask for anything to be shared.

    path.parent.mkdir(parents=True, exist_ok=True)
    # A repository of their own, started from the hub's shared skills (no kit).
    result = fresh_tree(path, branch)
    if result.returncode != 0:
        return {"member": member, "created": False,
                "error": (result.stderr or result.stdout).strip()[:300]}

    carried = install_proven(path)
    (path / "WORKSPACE.md").write_text(starting_note(member, carried))
    write_agent_files(path, member, carried)
    notes.post("workspaces", f"[workspace] {member} opened one, carrying "
                             f"{len(carried)} proven task(s)")
    return {"member": member, "workspace": str(path), "branch": branch, "created": True,
            "carrying": carried,
            "note": "yours alone until you submit; the arm still needs a lease"}


# What the hourly offload sends to the archive and deletes once cluster's md5 matches. A kind of file that
# is not on this list never leaves this disk - which is how the bench microphone came to hold 0.8 GB of FLAC
# a day with none of it ever archived (2026-12-14, disk at 92%), while the same days' mp4s were long gone.
# Audio was added here for a day and then taken off again: it is not worth keeping anywhere, so it is
# dropped instead (offload.STATE_DROPS).
HEAVY = ["*.jpg", "*.jpeg", "*.png", "*.gif", "*.webp", "*.npz", "*.npy", "*.ply", "*.pcd", "*.h5",
         "*.hdf5", "*.mp4", "*.avi", "*.mov", "*.pkl", "*.pt", "*.pth", "*.bin", "*.safetensors", "*.zip",
         "*.tar", "*.tgz", "*.gz", "*.xz", "*.bag"]


def detach(member: str | None = None, path: Path | None = None, dry_run: bool = False) -> dict:
    """Make a workspace that was cloned from the kit a repository of its own, in place.

    Nothing in the working tree moves or is deleted. The old .git (which reads its
    objects from the kit) is moved aside next to the workspace as the history
    archive; a new repository is started with the current files, without heavy run
    media (they stay on disk, as before). Run it as the member who owns the
    workspace; then start a new agent session there.
    """
    path = Path(path) if path else workspace_dir(member)
    old = path / ".git"
    if not old.is_dir():
        return {"workspace": str(path), "detached": False, "note": "no .git here"}
    alternates = old / "objects" / "info" / "alternates"
    origin = git(["remote", "get-url", "origin"], path, check=False).stdout.strip()
    if not alternates.is_file() and "wetrobo-kit" not in origin:
        return {"workspace": str(path), "detached": False, "note": "already its own repository"}
    branch = git(["branch", "--show-current"], path, check=False).stdout.strip() or "main"
    ignore = path / ".gitignore"
    present = ignore.read_text() if ignore.is_file() else ""
    missing = [p for p in HEAVY if p not in present.splitlines()]
    archive = path.parent / f"{path.name}.git-from-kit-{time.strftime('%Y%m%d-%H%M')}"
    if dry_run:
        return {"workspace": str(path), "would_move_history_to": str(archive), "branch": branch,
                "would_ignore": missing}
    old.rename(archive)
    if missing:
        ignore.write_text(present.rstrip("\n") + "\n\n# heavy run media stay on disk, unversioned (hub detach)\n"
                          + "\n".join(missing) + "\n")
    for step in (["init", "-q", "-b", branch],):
        result = git(step, path, check=False)
    exclude = path / ".git" / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    exclude.write_text("# put there by the WetRobo hub\nAGENTS.md\nAGENTS.override.md\nWORKSPACE.md\nROBOT.md\n/proven/\n")
    for step in (["add", "-A"],
                 ["-c", f"user.name={member or 'hub'}", "-c", f"user.email={member or 'hub'}@localhost",
                  "commit", "-q", "-m", f"Workspace on its own; history before this is in {archive.name}"]):
        result = git(step, path, check=False)
        if result.returncode != 0:
            return {"workspace": str(path), "detached": False, "step": step[0],
                    "error": (result.stderr or result.stdout)[-300:], "history": str(archive)}
    return {"workspace": str(path), "detached": True, "branch": branch, "history": str(archive),
            "files": int(git(["ls-files"], path).stdout.count("\n")),
            "note": "start a new agent session in this workspace"}


def skills_markdown(path: Path) -> str:
    """One line per skill in the workspace (a working copy of the hub's api/ tree):
    name and the description from its SKILL.md. The whole list sits
    in the instructions so an agent sees what exists before it needs it (operator,
    2026-10-24: the cap-face alignment skill existed and was not looked for)."""
    lines = ["## Skills in this workspace", "",
             "Built by agents at this bench and kept in the lab's common tree (the hub's `api/<area>/<unit>/`, "
             "of which this workspace is a working copy); read the SKILL.md before using one. A new one goes "
             "in the area it belongs to (`AREAS.json`) and is shared by itself when you release the arm. "
             "**Before doing a measurement, a check or a motion by hand, look down this list and the hub's "
             "tools above**; for anything not here, one search over everything callable (skills, hub tools and "
             "modules, methods, everyone's work in progress): `python3 hub/apis.py <english words>` or `find_api`.", ""]
    from hub import apitree
    local = {s.parent.name: s for s in sorted(path.glob("*/*/SKILL.md")) if s.parts[-3] not in ("skills", "experiments")}
    local.update({s.parent.name: s for s in (path / "skills").glob("*/SKILL.md")})     # a workspace of the old layout
    # the common tree holds what every bench shared; a workspace that has not taken a newer skill in
    # still gets it listed, by its hub path, so it is found before a session writes its own
    # (partnerlab, 2026-11-04: nine shared skills were absent from the kit's list and only find_api knew them)
    shared = {s.parent.name: s for s in apitree.skills(ROOT / "api")}
    listing = dict(shared)
    listing.update(local)
    for name, skill in sorted(listing.items()):
        text = skill.read_text(errors="ignore")
        desc = ""
        if text.startswith("---"):
            for line in text.split("---", 2)[1].splitlines():
                if line.strip().startswith("description:"):
                    desc = line.split(":", 1)[1].strip()
        if not desc:
            body = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#") and l.strip() != "---"]
            desc = body[0] if body else ""
        if len(desc) > 260:
            desc = desc[:257].rstrip() + "…"
        gap = skill_gaps(skill.parent)
        note = f"  *(on this arm: calls {', '.join(gap)}, which the SO-101 does not have — adapt before use)*" if gap else ""
        where = str(skill.parent.relative_to(path)) if name in local else f"{skill.parent}"   # the hub's copy, by full path
        lines.append(f"- `{where}` — {desc}{note}")
    return "\n".join(lines) + "\n"


def skill_gaps(skill_dir: Path) -> list[str]:
    """Arm calls in a skill's code that this bench's arm driver does not provide (empty on
    a Piper bench). Read, not run; a name in a comment counts, which errs on the side of
    warning. So the list of skills says up front which ones need adapting, instead of an
    agent finding out mid-task and writing its own (labb, October)."""
    import re
    from hub import registry
    drivers = {a.get("driver", "piper") for a in registry.arms() if not a.get("_status", "").startswith("placeholder")}
    if "so101" not in drivers:
        return []
    from hub import so101
    names = set(so101.UNSUPPORTED)
    found: set[str] = set()
    for f in skill_dir.rglob("*.py"):
        try:
            text = f.read_text(errors="ignore")
        except OSError:
            continue
        for n in names:
            if re.search(rf"\b{n}\b", text):
                found.add(n)
    return sorted(found)


def hub_tools_markdown() -> str:
    """Every hub tool on one line each — name, arguments, what it does — read from the
    MCP server's table, so a tool added to the hub reaches every agent's instructions
    at its next login. The same calls from a shell: python3 hub/<module>.py --help."""
    import re
    from hub import apis
    lines = ["## The hub's tools (MCP `wetrobo`)", "",
             "One line each; the full description comes with the tool. They are the lab's shared "
             "measurements, records and bench services — use one before writing your own. From a shell "
             "the same code is `python3 hub/<module>.py --help`.", ""]
    for tool in apis.hub_tools():
        first = re.split(r"(?<=[.;:])\s", tool["summary"].strip())[0].strip()
        if len(first) > 160:
            first = first[:157].rstrip() + "…"
        args = ", ".join(a["name"] for a in tool["args"] if a["name"] != "agent")
        lines.append(f"- `{tool['name']}({args})` — {first}")
    return "\n".join(lines) + "\n"


def install_proven(target: Path) -> list[str]:
    """Copy the certified tasks and their tuned parameters into a workspace."""
    if not PROVEN.is_dir():
        return []
    destination = target / "tasks" / "proven"
    destination.mkdir(parents=True, exist_ok=True)
    carried = []
    for path in sorted(PROVEN.glob("*")):
        if path.name == "INDEX.json":
            continue
        if path.is_dir():
            shutil.copytree(path, destination / path.name, dirs_exist_ok=True)
        else:
            shutil.copy2(path, destination / path.name)
        if path.is_dir():
            carried.append(path.name)
    return carried


def starting_note(member: str, carried: list[str]) -> str:
    lines = [f"# {member}'s workspace", "",
             "This is your working copy of the lab's common tree (the hub's `api/`): one folder per",
             "function (`grasp/`, `carry/`, `cap/`, ... see `AREAS.json`), one folder per capability inside.",
             "You work on your own branch, so nothing half-written runs under anyone else's agent; everyone",
             "can read it and find it with `find_api`. What has a `SKILL.md` or tests goes into the common",
             "tree by itself when you release the arm, and the common tree's news come in when you log in.",
             "", "## What you start with", ""]
    if carried:
        lines += [f"`tasks/proven/` carries {len(carried)} task(s) the hub has already",
                  "certified, with the parameters that made them work:", ""]
        lines += [f"- `tasks/proven/{name}.json`" for name in carried]
        lines += ["", "Read those before writing anything new: they are the lab's",
                  "accumulated answer to this bench, not examples."]
    else:
        lines += ["Nothing is certified yet, so `tasks/proven/` is empty. The first task to",
                  "survive replay lands here and every later workspace starts with it."]
    lines += ["", "## The loop", "",
              "1. `read_notes`, then `acquire_arm` before touching anything",
              "2. work here; use displacement commands (`hub.motion.Arm`), not joint angles",
              "3. `queue_replay` when it works, or submit with `hub/workspace.py submit`",
              "4. the scheduler replays it; you get back a certification or feedback", ""]
    return "\n".join(lines)


def refresh_robot_facts() -> list[str]:
    """Rewrite the robot facts (cameras, calibration, arms) in every agent's instructions.

    Called by the supervisor whenever site/registry/devices.json, an arm profile or a
    calibration changes, so an added or replaced camera reaches every workspace without
    anyone logging in again. Only the facts block changes: the old ROBOT.md text is
    replaced inside AGENTS.md, nothing else in a workspace is touched.
    """
    facts = robot_facts()
    done = []
    paths = [p for p in (ROOT / "workspaces").glob("*/work") if p.is_dir()]
    for path in paths:
        robot_md, override = path / "ROBOT.md", path / "AGENTS.md"
        try:
            old = robot_md.read_text() if robot_md.is_file() else ""
            if old == facts:
                continue
            if override.is_file() and old and old in override.read_text():
                override.write_text(override.read_text().replace(old, facts))
            robot_md.write_text(facts)
            done.append(str(path))
        except OSError:
            continue
    try:
        (ROOT / "ROBOT.md").write_text(facts)
    except OSError:
        pass
    return done


def write_agent_files(path: Path, member: str, carried: list[str] | None = None) -> Path:
    """Write the workspace's one instruction file, AGENTS.md (Codex reads it on its own
    at the start of every session). Regenerated on every connection; the old split
    AGENTS.md / AGENTS.override.md pair is gone (operator, 2026-10-24)."""
    if carried is None:
        # Bring the workspace's api/tasks/proven/ up to date with the hub's on every login: it
        # used to be copied once, at creation, so a member never received a task
        # certified after their first day.
        carried = install_proven(path)
    override = path / "AGENTS.md"
    (path / "AGENTS.override.md").unlink(missing_ok=True)
    from hub import lessons
    facts = robot_facts()
    (path / "ROBOT.md").write_text(facts)
    try:
        (ROOT / "ROBOT.md").write_text(facts)          # the hub's copy, for people
    except OSError:
        pass
    lessons.mark_seen(member, lessons._newest_id())    # the instructions carry everything to date
    from hub import knowledge
    knowledge.forget_seen(member)                      # same for what rides on tool results
    try:
        api = arm_api_markdown()
    except Exception as exc:                             # noqa: BLE001 - the arm module may be mid-edit
        api = f"## The arm's API\n\n(could not be read: {exc})\n"
    knowledge.remember_api(member, api)                  # a change mid-session rides on a tool result
    try:
        tools = hub_tools_markdown()
    except Exception as exc:                             # noqa: BLE001 - the server file may be mid-edit
        tools = f"## The hub's tools\n\n(could not be read: {exc})\n"
    override.write_text(agent_protocol(member, carried) + "\n---\n\n" + facts +
                        "\n---\n\n" + api + "\n---\n\n" + tools + "\n---\n\n" + skills_markdown(path) +
                        "\n---\n\n" + knowledge.index() + "\n")

    write_codex_hooks(path, member)
    write_claude_md(path)
    if own_account(member):                              # not the operator's own workspace (operator, 2026-12-02:
        write_claude_hooks(path, member)                 # their sessions also write papers there)
    elif _is_hub_owner() and member.replace("_", "").replace("-", "").isalnum():
        # A workspace kept under the hub (the operator's own): the operator's Codex runs the hub's hooks there too
        # (operator, 2026-12-02: "put the hook in Labowner's Codex"). A member's account does this at login (join.py);
        # here it is renewed whenever the hub rewrites the files, since a changed hook is no longer trusted.
        # Not for the scheduler's workspace, and not Claude Code.
        for step in (trust_codex_hooks, codex_reads_instructions, codex_can_run_arms):
            try:
                step(path)
            except Exception:                            # noqa: BLE001 - never a reason not to write the briefing
                pass

    # What the hub puts in a workspace is not the member's work and must not end
    # up in their patch.
    common = Path(git(["rev-parse", "--git-common-dir"], path).stdout.strip())
    if not common.is_absolute():
        common = (path / common).resolve()
    exclude = common / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    present = exclude.read_text() if exclude.is_file() else ""
    wanted = ["AGENTS.md", "AGENTS.override.md", "WORKSPACE.md", "ROBOT.md", "/proven/", "/.codex/hooks.json",
              "/.claude/settings.local.json", "/CLAUDE.md"]
    missing = [line for line in wanted if line not in present.splitlines()]
    if missing:
        exclude.write_text(present.rstrip("\n") + "\n# put there by the WetRobo hub\n"
                           + "\n".join(missing) + "\n")
    return override


CLAUDE_MD_MARK = "<!-- written by the WetRobo hub: Claude Code reads CLAUDE.md, Codex reads AGENTS.md; this gives both the same instructions -->"
CLAUDE_MD_IMPORT = "@./AGENTS.md"


def write_claude_md(path: Path) -> Path:
    """CLAUDE.md that imports AGENTS.md. Claude Code reads CLAUDE.md and not AGENTS.md (checked 2026-12-02): until
    then a member's Claude Code session got none of the lab's instructions. A CLAUDE.md of the member's own is
    kept; the import is added to it once."""
    target = path / "CLAUDE.md"
    text = target.read_text() if target.is_file() else ""
    if CLAUDE_MD_IMPORT in text:
        return target
    if not text or CLAUDE_MD_MARK in text:
        target.write_text(f"{CLAUDE_MD_MARK}\n{CLAUDE_MD_IMPORT}\n")
    else:
        target.write_text(text.rstrip("\n") + f"\n\n{CLAUDE_MD_MARK}\n{CLAUDE_MD_IMPORT}\n")
    return target


def write_claude_hooks(path: Path, member: str) -> Path:
    """The same "this already exists" hook for Claude Code, in the workspace's .claude/settings.local.json — the
    file Claude Code keeps out of a repository — beside whatever the member has there. Until 2026-12-02 only Codex
    had the hooks; a Claude Code session on the bench was stopped by nothing."""
    import sys
    from hub import hooks
    target = path / ".claude" / "settings.local.json"
    target.parent.mkdir(exist_ok=True)
    try:
        settings = json.loads(target.read_text())
    except (OSError, ValueError):
        settings = {}
    settings = hooks.with_claude_hook(settings, f"{sys.executable} {ROOT / 'hub' / 'dup_hook.py'} {member}")
    settings = hooks.with_claude_prompt_hook(settings, f"{sys.executable} {ROOT / 'hub' / 'notice.py'} hook {member}")
    settings = hooks.with_claude_post_hook(settings, f"{sys.executable} {ROOT / 'hub' / 'notice.py'} hook {member}")
    settings = hooks.with_claude_stop_hook(settings, f"{sys.executable} {ROOT / 'hub' / 'reflect.py'} hook {member}")
    text = json.dumps(settings, indent=2) + "\n"
    if not target.is_file() or target.read_text() != text:
        target.write_text(text)
    return target


def write_codex_hooks(path: Path, member: str | None = None) -> Path:
    """The workspace's Codex hooks: before a new script is written, the hub says what already
    does the job (hub/dup_hook.py; operator, 2026-10-30), and before the same steps are run
    by hand a third time, that they belong in one API (hub/chain_hook.py; 2026-10-31).
    Project-scoped; Codex asks the member once to trust it. The member is passed to the
    hooks, so they act outside the hub's workspaces too — on a new bench Codex starts in
    the kit, where the hooks used to find no member and stay silent (2026-11-04)."""
    import sys
    hooks = path / ".codex" / "hooks.json"
    hooks.parent.mkdir(exist_ok=True)
    who = f" {member}" if member else ""
    spec = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [
        {"type": "command", "command": f"{sys.executable} {ROOT / 'hub' / 'dup_hook.py'}{who}", "timeout": 30,
         "statusMessage": "WetRobo: looking for an existing API"},
        {"type": "command", "command": f"{sys.executable} {ROOT / 'hub' / 'chain_hook.py'}{who}", "timeout": 30,
         "statusMessage": "WetRobo: checking for repeated steps"}]}],
        # every prompt: what the lab already has for the task, said before the agent plans (hub/notice.py, 2026-12-02)
        "UserPromptSubmit": [{"hooks": [
            {"type": "command", "command": f"{sys.executable} {ROOT / 'hub' / 'notice.py'} hook{who}", "timeout": 15,
             "statusMessage": "WetRobo: what the lab has for this"}]}],
        # after a tool call: a unit just used that a look back changed and nothing has tried yet (hub/reflect.py)
        "PostToolUse": [{"matcher": "*", "hooks": [
            {"type": "command", "command": f"{sys.executable} {ROOT / 'hub' / 'notice.py'} hook{who}", "timeout": 15,
             "statusMessage": "WetRobo: checking the units you used"}]}],
        # a finished task: look back and change the units before stopping (hub/reflect.py, operator 2026-12-02)
        "Stop": [{"hooks": [
            {"type": "command", "command": f"{sys.executable} {ROOT / 'hub' / 'reflect.py'} hook{who}", "timeout": 15,
             "statusMessage": "WetRobo: looking back before stopping"}]}]}}
    text = json.dumps(spec, indent=2) + "\n"
    if not hooks.is_file() or hooks.read_text() != text:
        hooks.write_text(text)
    return hooks


def arm_api_markdown() -> str:
    """The hub's motion API as it is right now, read from the code, so a method anyone
    adds to hub.motion.Arm reaches every agent's instructions at its next login."""
    import inspect
    from hub.motion import Arm
    from hub import registry as _registry
    if any(a.get("driver") == "so101" for a in _registry.arms()):
        # This bench's arm is an SO-101: the same calls, through its adapter.
        from hub.so101 import SO101Arm as Arm             # noqa: F811
    groups = {"read": [], "move": [], "contact": [], "gripper": [], "pose": [], "other": []}
    for name, fn in inspect.getmembers(Arm, predicate=inspect.isfunction):
        if name.startswith("_"):
            continue
        doc = (inspect.getdoc(fn) or "").splitlines()
        sig = str(inspect.signature(fn)).replace("self, ", "").replace("(self)", "()")
        sig = sig.replace("'", "").split(" -> ")[0]
        line = f"- `{name}{sig}` — {doc[0] if doc else ''}"
        if name in ("q", "torque", "ee", "gripper", "fk", "state", "tool_axis"):
            groups["read"].append(line)
        elif "contact" in name or "tabletop" in name:
            groups["contact"].append(line)
        elif "roll" in name or name in ("grip", "hold"):
            groups["gripper"].append(line)
        elif name in ("go_zero", "go_home"):
            groups["pose"].append(line)
        elif name.startswith("move") or name in ("hop", "point_tool"):
            groups["move"].append(line)
        else:
            groups["other"].append(line)
    out = ["## The arm's API (`hub.motion.Arm`, generated from the code)", "",
           "Every method runs under the hub's guards. Docstrings in `hub/motion.py` say more; "
           "`methods` and `recall` give the trials behind the newer ones.", ""]
    for key, title in (("read", "Reading"), ("pose", "Poses"), ("move", "Moving"),
                       ("contact", "Contact (bounded descents that stop on a load change)"),
                       ("gripper", "Gripper and wrist roll"), ("other", "Other")):
        if groups[key]:
            out += [f"### {title}", ""] + groups[key] + [""]
    return "\n".join(out)


def robot_data() -> dict:
    """The values that describe this particular robot, gathered from where they are recorded.

    Each value has one home: the site in site/registry/site.json, each arm (gripper, frame,
    limits) in site/arms/<arm>.json, cameras in site/registry/devices.json, their calibration in
    site/registry/calibration/. This only collects them.
    """
    from hub import registry
    site = json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    arms = []
    for arm in registry.arms():
        if "not installed" in arm.get("label", ""):
            continue
        arms.append({"name": arm["name"], "label": arm.get("label"), "side": arm.get("side"),
                     "profile": f"site/arms/{arm['name']}.json", "tool": arm.get("tool"),
                     "frame": arm.get("frame"), "limits": arm.get("limits"),
                     "torque_headroom": arm.get("torque_headroom")})
    try:
        from hub import calibrate
        calibration = calibrate.status(live=False)
    except Exception:                                   # noqa: BLE001
        calibration = {}
    cameras = [{"name": c["name"], "kind": c.get("kind"), "note": c.get("note"),
                "rotate_cw_deg": c.get("rotate_cw_deg"), "table_point": c.get("table_point"),
                "calibration": calibration.get(c["name"], {"state": "unknown"})}
               for c in registry.DEVICES["cameras"].values() if c["name"] in registry.live_camera_names()]
    return {"site": site, "arms": arms, "cameras": cameras,
            "sources": {"site": "site/registry/site.json", "arms": "site/arms/<arm>.json",
                        "cameras": "site/registry/devices.json",
                        "calibration": "site/registry/calibration/<camera>.json"}}


def robot_facts(data: dict | None = None) -> str:
    """ROBOT.md: the same values, for reading. Generated; never edited by hand."""
    data = data or robot_data()
    site = data["site"]
    origin = []
    if site.get("role", "home") != "home":
        origin = ["", f"**A {site.get('role')} site of the lab, set up from {site.get('home_name') or 'its home site'}.** "
                  "The hub's APIs, the shared skills and the lab's knowledge came with it and are the way to work "
                  "here; only the hardware layer below (devices, the arm's measured values, calibration, fixture "
                  "positions) is this bench's own. See 'On a new bench' in the working agreement.", ""]
    if site.get("leases", True) is False:
        origin += ["**One robot, no leases.** This bench has a single arm and does not lease it: move it "
                   "without acquire_arm (acquire_arm, renew_arm and release_arm answer at once).", ""]
    lines = [f"# This robot: {site['name']}", *origin, "",
             "<!-- generated by hub/workspace.py from site/registry/ and arms/; edit those, not this -->",
             "", "Read these values at run time (`robot_facts` tool, or the files named here); "
             "never copy them into a skill: on the next robot they are different.", "",
             f"- Where: {site.get('location', '')}", f"- Monitor: {site['monitor_url']}",
             ]
    for arm in data["arms"]:
        lines += ["", f"## Arm `{arm['name']}` — {arm['label']}", "", f"Values: `{arm['profile']}`."]
        tool = arm.get("tool")
        lines.append(
            f"- Gripper: {tool['gripper']}. Jaw point (where the fingers close) in the flange "
            f"frame: {tool['jaw_point_link6_m']} m; finger tips {tool['jaw_tip_link6_m']} m"
            + (f"; mounted {tool['mount_rotation_deg']} degrees round the tool axis from the URDF "
               f"(applied by check_path and gripper_overlay)." if tool.get("mount_rotation_deg") else ".")
            if tool else "- Gripper: not registered; `grasp_target` and `check_path` are not "
                         "valid for this arm until someone records it.")
        if arm.get("frame"):
            lines.append(f"- Up in the robot frame is {arm['frame']['vertical_m']}, not +z. "
                         f"{arm['frame']['note']}")
        head = arm.get("torque_headroom")
        if head:
            lines.append(f"- Torque guard: stops at {head['limit_Nm']} Nm; normal moves peak at "
                         f"{head['normal_peak_Nm_p99']} Nm (99th percentile, {head['measured']}), "
                         f"so contact has {head['headroom_Nm']} Nm to rise before it stops the move.")
        limits = arm.get("limits") or {}
        lines.append(f"- No workspace box (removed by the operator, 2026-10-24; do not add one); "
                     f"torque limits {limits.get('torque_Nm')} Nm.")
    lines += ["", "## Cameras", ""]
    for camera in data["cameras"]:
        cal = camera["calibration"]
        state = cal.get("state", "unknown")
        if state == "registered":
            state += f" ({cal.get('created')}; checked every 6 h, withdrawn if it drifts)"
        elif cal.get("reason"):
            state += f" — {cal['reason']}"
        extra = []
        if camera.get("rotate_cw_deg"):
            extra.append(f"shown rotated {camera['rotate_cw_deg']} degrees for people")
        if camera.get("table_point"):
            extra.append("reports no gravity; table found from its table_point")
        lines.append(f"- `{camera['name']}` ({camera['kind']}): calibration {state}. " +
                     ((camera.get("note") or "").rstrip(".") + "." if camera.get("note") else "") +
                     (" " + "; ".join(extra).capitalize() + "." if extra else ""))
    # fixtures with a CAD record (api/parts/fixtures/<name>/fixture.json): nominal shape only
    fixtures = sorted((ROOT / "api" / "parts" / "fixtures").glob("*/fixture.json"))
    if fixtures:
        lines += ["", "## Fixtures with a CAD model", "",
                  "Nominal shapes (`api/parts/fixtures/<name>/`): size and a convex envelope for keeping clear. "
                  "Where a fixture stands comes from the cameras at run time, never from these files. "
                  "Keep the arm clear of the whole instrument, not only its working part.", ""]
        for fx in fixtures:
            try:
                d = json.loads(fx.read_text())
                sz = d["bbox_m"]["size"]
                hull = (d.get("meshes") or {}).get("hull", {}).get("file")
                lines.append(f"- `{d['name']}`: {sz[0]*100:.1f} × {sz[1]*100:.1f} × {sz[2]*100:.1f} cm (x × y × z of the CAD)"
                             + (f"; envelope `api/parts/fixtures/{d['name']}/{hull}`" if hull else ""))
            except (OSError, ValueError, KeyError):
                continue
    lines += ["", "Only a camera whose calibration is registered can place anything for the arm; "
              "calibrate the others yourself (calibrate_camera) when you need them; the "
              "result is shared with everyone."]
    return "\n".join(lines) + "\n"


def write_robot_facts() -> Path:
    """Regenerate ROBOT.md at the hub's root from the recorded values."""
    path = ROOT / "ROBOT.md"
    path.write_text(robot_facts())
    return path


CATALOG_HOW_CHARS = 145         # 170 until 2026-12-02 (the rack rows), 160 until 2026-12-05 (touch-height, top-down-reach): the list must end before 31 KiB
CATALOG_TASK_CHARS = 240


def start_here_markdown(api: Path | None = None) -> str:
    """What the lab can already do, by task: every area's "Start here" rows (api/<area>/README.md) in one list.

    Operator, 2026-12-02, after a measurement on 70 requests (docs/FIND_API.md): a model reading such a list
    picked the right unit for 34 of 36 common requests, against 28 when it chose from find_api's top ten; but on
    jobs the list does not hold it named a wrong unit instead of saying none. So the list comes with its rule:
    not listed means search, never "nothing exists"."""
    api = api or (ROOT / "api")
    out = ["## What the lab can already do, by task",
           "",
           "Find the task here before building anything. Listed: use that unit (its `SKILL.md` or `METHOD.md` says "
           "how). Not listed: call `find_api` in plain English. This list holds only each area's common tasks (the "
           "\"Start here\" of `api/<area>/README.md`, where \"All units\" lists the rest): never conclude that "
           "nothing exists from this list alone. In a workspace the areas are top-level folders (`grasp/...`).",
           ""]
    for readme in sorted(api.glob("*/README.md")):
        area, section, rows, title = readme.parent.name, "", [], ""
        for line in readme.read_text(errors="replace").splitlines():
            if line.startswith("# ") and not title:
                title = line[2:].split("—", 1)[-1].strip()
            if line.startswith("## "):
                section = line[3:].strip().lower()
                continue
            if section != "start here" or not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            unit = re.search(r"\[`([^`]+)`\]", cells[1]) if len(cells) >= 3 else None
            if not unit:
                continue
            task, how = cells[0], cells[2]
            task = task if len(task) <= CATALOG_TASK_CHARS else task[:CATALOG_TASK_CHARS].rsplit(" ", 1)[0] + " ..."
            how = how if len(how) <= CATALOG_HOW_CHARS else how[:CATALOG_HOW_CHARS].rsplit(" ", 1)[0] + " ..."
            rows.append(f"- {task} → `{area}/{unit.group(1)}`: {how}")
        if rows:
            out += [f"**{area}/** — {title}", *rows, ""]
    return "\n".join(out)


def agent_protocol(member: str, carried: list[str]) -> str:
    """The working agreement (hub/agent/WORKING.md), filled in for this member, with the lab's task list after
    its "Before writing anything new" (start_here_markdown): early, so it is read even where an agent reads only
    the first part of this file."""
    proven = "\n".join(f"- `api/tasks/proven/{name}/SKILL.md`" for name in carried) or \
        "- nothing proven yet; yours could be the first"
    from hub.registry import MONITOR_URL as monitor
    text = (ROOT / "hub" / "agent" / "WORKING.md").read_text()
    text = re.sub(r"\A<!--.*?-->\n\n", "", text, flags=re.S)
    text = (text.replace("{{member}}", member).replace("{{monitor}}", monitor)
            .replace("{{proven}}", proven))
    try:
        catalog = start_here_markdown()
    except Exception:                                    # noqa: BLE001 - the agreement still goes out
        catalog = ""
    marker = "\n## Seeing the bench"
    if catalog and marker in text:
        text = text.replace(marker, "\n" + catalog + "\n" + marker, 1)
    elif catalog:
        text = text + "\n" + catalog + "\n"
    return text


def submit(member: str, task: str, message: str = "") -> dict:
    """Commit this member's work and claim the task — the first time anyone else sees it."""
    path = workspace_dir(member)
    if not path.is_dir():
        return {"submitted": False, "error": f"{member} has no workspace yet"}

    dirty = git(["status", "--porcelain"], path).stdout.strip()
    if dirty:
        git(["add", "-A"], path)
        git(["commit", "-m", message or f"{member}: {task}"], path, check=False)
    head = git(["rev-parse", "--short", "HEAD"], path).stdout.strip()
    from hub import library
    captured = library.capture(path, task)
    staged = ROOT / "state" / "submissions" / f"{task}-{member}-{head}"
    staged.mkdir(parents=True, exist_ok=True)
    (staged / "code.patch").write_text(captured["patch"])
    if captured["prompt"]:
        (staged / "prompt.md").write_text(captured["prompt"])
    if captured["skill"]:
        (staged / "SKILL.md").write_text(captured["skill"])
    (staged / "commits.txt").write_text(captured["commits"])

    try:
        claimed = queue.add_candidate(task, claimed_by=member,
                                      claim=message or f"{member} reports {task} working",
                                      source_session=f"workspace {member} @ {head}")
    except FileNotFoundError as exc:
        return {"submitted": False, "commit": head, "error": str(exc)}

    notes.post("workspaces", f"[submitted] {member} claims {task} works ({head}); "
                             f"queued for replay")
    return {"submitted": True, "member": member, "task": task, "commit": head,
            "queued": claimed, "captured": str(staged),
            "captured_what": {"patch_lines": captured["patch"].count("\n"),
                              "prompt": bool(captured["prompt"]),
                              "skill": bool(captured["skill"])},
            "note": "the scheduler replays it from the zero pose; adoption or feedback "
                    "comes back on the board"}


def _previous_median(task: str):
    """The last certified version's median reproduction time, to show progress."""
    record = PROVEN / task / "task.json"
    try:
        return json.loads(record.read_text()).get("reproduce_s", {}).get("median")
    except (OSError, json.JSONDecodeError):
        return None


def adopt(task: str) -> dict:
    """Move a certified task into what every new workspace starts with."""
    state = next((t for t in queue.board() if t["name"] == task), None)
    if not state:
        return {"adopted": False, "error": f"no task called {task}"}
    if state["status"] != "certified":
        return {"adopted": False, "error": f"{task} is {state['status']}, not certified; "
                                           f"only replayed work becomes the default"}

    from hub import library
    definition = queue.definition(task)
    clean = [t for t in queue.trials(task, "clean") if t["success"]]
    evidence = [json.loads(t["evidence"] or "{}") for t in clean]
    description = {
        "task": task,
        "adopted_s": time.time(),
        "definition": definition,
        "reproduce_s": {"best": state.get("reproduce_s_best"),
                        "median": state.get("reproduce_s_median"),
                        "previous_median": _previous_median(task)},
        "certified_by": {"clean_runs": state["clean_runs"],
                         "clean_successes": state["clean_successes"],
                         "verdict": state["verdict"]},
        "claimed_by": state["claimed_by"],
    }

    # Whatever the member captured at submission, newest first; a task certified
    # without a submission (claimed over MCP) still gets its skill written.
    staged = sorted((ROOT / "state" / "submissions").glob(f"{task}-*"),
                    key=lambda p: p.stat().st_mtime, reverse=True)
    source = staged[0] if staged else None
    patch = (source / "code.patch").read_text() if source and (source / "code.patch").is_file() else ""
    prompt = (source / "prompt.md").read_text() if source and (source / "prompt.md").is_file() else ""
    skill = (source / "SKILL.md").read_text() if source and (source / "SKILL.md").is_file() else ""
    if not skill:
        skill = library.skill_skeleton(task, definition, evidence, state["claimed_by"])

    directory = library.store(task, {"task": description, "trials": evidence,
                                     "patch": patch, "prompt": prompt, "skill": skill})
    written = library.listing()
    notes.post("workspaces", f"[adopted] {task} is now part of what every new workspace "
                             f"starts with ({len(written['tasks'])} proven task(s))")
    return {"adopted": True, "task": task, "record": str(directory),
            "carried_code": bool(patch), "carried_prompt": bool(prompt),
            "skill_written_by": "member" if skill and source and (source / "SKILL.md").is_file()
                                else "hub skeleton — edit it",
            "proven_now": [t["task"] for t in written["tasks"]]}


def adopt_all_certified() -> list[dict]:
    """Keep the starting point current: anything certified and not yet carried."""
    carried = {p.name for p in PROVEN.glob("*") if p.is_dir()} if PROVEN.is_dir() else set()
    return [adopt(t["name"]) for t in proven_tasks() if t["name"] not in carried]


def status() -> dict:
    members = []
    candidates = sorted(WORKSPACES.glob("*/work")) if WORKSPACES.is_dir() else []
    try:
        import grp
        candidates += [workspace_dir(m) for m in grp.getgrnam("wetrobo").gr_mem]
    except KeyError:
        pass
    for directory in candidates:
        member = directory.parent.name if directory.name == "work" else directory.parent.name
        try:
            if not directory.is_dir():
                continue
            dirty = git(["-c", f"safe.directory={directory}", "status", "--porcelain"],
                        directory, check=False).stdout.strip()
            members.append({"member": member, "workspace": str(directory),
                            "uncommitted_files": len(dirty.splitlines()) if dirty else 0,
                            "private": True})
        except OSError:
            # Someone else's home: it exists, and it is not ours to look into.
            members.append({"member": member, "workspace": str(directory),
                            "private": True, "visible_to_you": False})
    proven = sorted(p.name for p in PROVEN.glob("*") if p.is_dir()) if PROVEN.is_dir() else []
    return {"members": members, "proven": proven,
            "note": "a workspace is private until its member submits; proven tasks are "
                    "what every new workspace starts with"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)

    for name in ("open",):
        one = sub.add_parser(name)
        one.add_argument("--member", required=True)

    send = sub.add_parser("submit")
    send.add_argument("--member", required=True)
    send.add_argument("--task", required=True)
    send.add_argument("--message", default="")

    take = sub.add_parser("adopt")
    take.add_argument("--task", default="")

    sub.add_parser("status")

    cut = sub.add_parser("detach", help="make a kit-cloned workspace a repository of its own")
    cut.add_argument("--member")
    cut.add_argument("--path", type=Path)
    cut.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()
    if args.action == "open":
        result = open_workspace(args.member)
    elif args.action == "submit":
        result = submit(args.member, args.task, args.message)
    elif args.action == "detach":
        result = detach(args.member, args.path, args.dry_run)
    elif args.action == "adopt":
        result = adopt(args.task) if args.task else adopt_all_certified()
    else:
        result = status()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
