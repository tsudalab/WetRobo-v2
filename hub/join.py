"""How a lab member gets in, and what their agent is pointed at when they do.

MCP is how an agent reaches the things the lab shares — the arms, the leases, the
cameras, the notes board, the replay queue. It is not how anyone edits code. Code
is edited the ordinary way, with the agent's own file tools, inside that member's
own workspace on this machine. Agents run here: a member logs in and starts Codex in
their workspace, and that Codex has the lab's tools.

An agent on a member's own computer is not connected to the hub (operator, 2026-12-04:
「自分の PC の agent を hub につなぐ設定…これを拒否。今後なし」): its conversation would stay on
that computer, out of the lab's review, the archive and the look back. So `invite`
prints only the line to add to this machine's `authorized_keys` (which pins that key to
that member and drops it straight into their workspace), and `enter` turns away a
request to start the hub's MCP server from outside, saying how to work instead.

`enter` is what that line runs. It opens the member's workspace if they have none,
tells the hub who is arriving, and hands them a shell or their agent there.

    python3 hub/join.py invite --member member_k --key "ssh-ed25519 AAAA... member_k@laptop"
    python3 hub/join.py enter  --member member_k            # what the key runs
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import signal
import threading
import time
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import directives, leases, library, notes, workspace  # noqa: E402

PYTHON = sys.executable
THIS_HOST = os.uname().nodename


def invite(member: str, public_key: str, host: str = THIS_HOST) -> dict:
    """Everything the member needs, and the one line that goes on this machine."""
    entry = f"{PYTHON} {ROOT / 'hub/join.py'} enter --member {member}"
    authorized = (f'command="{entry}",no-agent-forwarding,no-port-forwarding,'
                  f'no-X11-forwarding {public_key.strip()}')

    return {
        "member": member,
        "add_to_authorized_keys": authorized,
        "where": "~/.ssh/authorized_keys on this machine",
        "how_they_work": [
            f"ssh {host}  — lands in their own workspace, nowhere else",
            "run `codex` there (signed in with their own account); it has the lab's tools",
            "the arm only moves for whoever holds the lease",
            "an agent on their own computer is not connected to the hub (operator, 2026-12-04)",
        ],
        "note": "the forced command pins this key to this member: the key cannot ask "
                "for a different member's workspace, and it gets no port forwarding",
    }


# Bumped whenever the first-login message changes, so members who saw an older one
# are shown the new one once (the old one told them a login that cannot work here).
# No editor servers on the bench machine (operator, firstbench, 2026-12-01). VS Code's Remote-SSH and its
# relatives install several hundred MB into the member's home and keep file watchers and language servers
# running beside the arms' control loops; the bench is worked through coding agents in a terminal. The
# message is the operator's own wording.
NO_EDITOR_SERVER = ("Please login & use your coding agent directly from your terminal and not from vscode etc. "
                    "The idea is to do everything through agents")
# Antigravity (a VS Code-based IDE, ~/.antigravity-ide-server) too, by the operator's decision (2026-12-12: 「やっぱり
# antigravityも禁止しよう。私がmember_dに伝える」), after hearing that its own agent works without the hooks and the
# hub's tools, so what it writes is neither checked against the units nor shared. Why, for people: README.md,
# "Why you log in from a terminal, with Codex or Claude Code".
EDITOR_SERVER_DIRS = (".vscode-server", ".vscode-server-insiders", ".vscode-server-oss", ".vscode-remote",
                      ".vscode-cli", ".vscode/cli", ".vscodium-server", ".cursor-server", ".windsurf-server",
                      ".trae-server", ".positron-server", ".kiro-server", ".antigravity-ide-server",
                      ".antigravity-server")


def editor_servers(home: Path | None = None) -> list[Path]:
    home = home or Path.home()
    return [home / name for name in EDITOR_SERVER_DIRS if (home / name).exists()]


def refuse_editor_servers(member: str, home: Path | None = None, say=None) -> list[str]:
    """Stop and remove any editor server in this member's home, and say why. Returns what was removed.

    Runs as the member, so it only ever touches their own processes and files. Called when they arrive
    and every few seconds while they are connected (watch_editor_servers)."""
    found = editor_servers(home)
    if not found:
        return []
    say = say or (lambda text: print(text, file=sys.stderr, flush=True))        # never stdout
    removed = []
    for path in found:
        subprocess.run(["pkill", "-u", str(os.getuid()), "-f", str(path)], capture_output=True)
        shutil.rmtree(path, ignore_errors=True)
        if path.is_file():
            path.unlink(missing_ok=True)
        if not path.exists():
            removed.append(path.name)
    rule = "!" * 68
    say(f"\n{rule}\n  {NO_EDITOR_SERVER}\n"
        f"  (removed from your account here: {', '.join(p.name for p in found)})\n{rule}\n")
    try:
        notes.post("join", f"[editor server refused] {member}: {', '.join(p.name for p in found)} removed")
    except Exception:                                   # noqa: BLE001 - the note is a courtesy
        pass
    return removed


def watch_editor_servers(member: str, child: subprocess.Popen, end_child: bool, poll_s: float = 2.0,
                         home: Path | None = None) -> threading.Thread:
    """While the member's command runs, refuse an editor server the moment it appears. A command sent
    over SSH without a terminal that starts one is an editor installing itself (VS Code pipes its
    installer to `bash`): that command is ended, so the editor shows the message instead of waiting.
    A person's own shell is left running."""
    stop = threading.Event()

    def loop():
        while child.poll() is None and not stop.is_set():
            if refuse_editor_servers(member, home) and end_child:
                child.editor_server_refused = True      # before it ends: the waiter reads this next
                try:
                    os.killpg(child.pid, signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    child.terminate()
                return
            stop.wait(poll_s)
    thread = threading.Thread(target=loop, daemon=True)
    thread.stop = stop                              # set it when the command has ended: no waiting out a poll
    thread.start()
    return thread


GUIDE_VERSION = "2026-10-08b"


def first_run_guide(member: str, path: Path) -> str:
    """One sentence: how to sign in and start the agent. The agent reads the rest."""
    # Plain `codex login` waits for a browser on this machine's localhost, which a
    # member's own browser cannot reach over SSH; the device code flow works here.
    return (f"\n  Welcome, {member}: run `codex login --device-auth` once (open the link in any "
            f"browser and enter the code), then start `codex` here — it already has the lab's "
            f"tools and reads the lab's instructions on its own.\n"
            f"  {NO_EDITOR_SERVER}.\n")


def signin_reminder(home: Path | None = None) -> str:
    """The sign-in line, for as long as this account has not signed in to Codex.

    It used to be printed on the first login only; a member who skipped it then never saw
    it again (operator, 2026-11-09: put it on the screen after login)."""
    home = home or Path.home()
    if (home / ".codex" / "auth.json").is_file():
        return ""
    return ("  CODEX   not signed in yet: run `codex login --device-auth` once "
            "(open the link in any browser, enter the code), then `codex` here.")


def briefing(member: str, path: Path, state: dict) -> str:
    """What a member needs to know the second they arrive, without reading anything.

    Everything here is already somewhere — the board, the directives, the arm
    status, the library. Printing it on arrival is the difference between a member
    who knows the flask moved and one who finds out by knocking it over.
    """
    rule = "─" * 68
    lines = [rule, f"  WetRobo — {member}", f"  {path}", rule]
    if signin_reminder():
        lines.append(signin_reminder())
    lines.append(f"  {NO_EDITOR_SERVER}.")

    pending = directives.live(member)
    if pending:
        lines.append("\n  LAB DIRECTIVES — read these before you touch anything")
        for item in pending:
            lines.append(f"    [{item['id']}] {item['body']}")
            lines.append(f"         (from {item['author']} — acknowledge_directive id={item['id']})")

    held = leases.all_leases()
    arms = []
    for status_path in sorted((ROOT / "state").glob("arm*.json")):
        if status_path.name.endswith(".token"):
            continue
        name = status_path.stem
        try:
            status = json.loads(status_path.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        age = time.time() - status.get("unix_s", 0)
        lease = held.get(name)
        if lease:
            arms.append(f"{name}: held by {lease['holder']} ({lease.get('purpose') or 'no purpose'})")
        elif age < 15:
            arms.append(f"{name}: free")
        else:
            arms.append(f"{name}: no reading ({age / 60:.0f} min old)")
    if arms:
        lines.append("\n  ARMS   " + "   ".join(arms))

    proven = library.listing().get("tasks", [])
    lines.append("\n  PROVEN — read before writing anything new")
    if proven:
        for item in proven:
            lines.append(f"    {item['task']:<22} {item.get('summary', '')[:44]}")
        lines.append("    → api/tasks/proven/<task>/SKILL.md, or the library tool")
    else:
        lines.append("    nothing yet — yours could be the first")

    recent = notes.read(limit=3)
    if recent:
        lines.append("\n  LATELY")
        for note in recent:
            when = time.strftime("%m-%d %H:%M", time.localtime(note.get("unix_s", 0)))
            lines.append(f"    {when}  {note.get('author', '')}: {note.get('body', '')[:56]}")

    lines += ["\n  THE LOOP   acquire_arm → go_zero() → move_by(metres) → submit_work",
              "             stop_arm needs no lease. AGENTS.md has the rest.", rule, ""]
    return "\n".join(lines)


FROM_OUTSIDE = ("The lab's agents run on this machine: log in with `ssh {host}` and start `codex` in your "
                "workspace. An agent on your own computer is not connected to the hub (operator, 2026-12-04).")


def from_own_computer(requested: str) -> bool:
    """A request, sent over SSH, to start the hub's MCP server: an agent on the member's own computer."""
    return "mcp_server" in requested


def enter(member: str, command: str = "") -> int:
    """The forced command: open the workspace, announce the arrival, hand it over."""
    if from_own_computer(command or os.environ.get("SSH_ORIGINAL_COMMAND", "")):
        print(FROM_OUTSIDE.format(host=THIS_HOST), file=sys.stderr)          # never stdout: that is the protocol
        notes.post("join", f"[turned away] {member}: an agent on their own computer asked for the hub's tools")
        return 2
    state = workspace.open_workspace(member)
    path = Path(state.get("workspace", workspace.workspace_dir(member)))
    if not path.is_dir():
        # Say what went wrong and leave a note for the lab, instead of only
        # dropping the connection with git's message, which is all a member saw.
        print(f"WetRobo could not create your workspace: {state.get('error', state)}\n"
              f"The lab has been told; try again later.", file=sys.stderr)  # never stdout
        notes.post("join", f"[workspace failed] {member}: {str(state.get('error', state))[:160]}")
        return 1

    if state.get("created"):
        notes.post("join", f"[joined] {member} has a workspace now, carrying "
                           f"{len(state.get('carrying', []))} proven task(s)")

    workspace.write_agent_files(path, member)      # keep the agent's briefing current
    # Their work must stay readable by the lab's review and archive: files their own
    # processes create are private (0600), which no default ACL overrides. Opened up
    # on every login and again when the session ends. Sign-in files are not touched.
    from hub import members
    os.umask(0o027)
    try:                                            # what changed in the lab's common tree comes in (never over theirs)
        from hub import commontree
        if workspace.own_account(member):           # lines that hid the lab's code from git go (operator,
            unhidden = commontree.unhide(path)      # 2026-12-17); nothing else of theirs is touched
            if unhidden:
                state["unhidden"] = unhidden
        state["common_tree"] = commontree.update(path)
    except Exception as exc:                        # noqa: BLE001 - never a reason not to log in
        state["common_tree"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    members.share_own(member)
    refuse_editor_servers(member)                   # one left from an earlier connection
    try:
        workspace.ensure_codex_config(PYTHON)      # the hub's tools, allowed, in their Codex
        workspace.ensure_global_instructions(member, path)   # warns if Codex starts elsewhere
    except OSError as exc:
        print(f"WetRobo could not update your Codex settings: {exc}", file=sys.stderr)
    try:                                            # without this Codex never runs the hub's hooks (2026-12-02)
        state["codex_hooks"] = workspace.trust_codex_hooks(path)
    except Exception as exc:                        # noqa: BLE001 - never a reason not to log in
        state["codex_hooks"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    try:                                            # and without this it reads only the first 32 KB of AGENTS.md
        state["codex_hooks"]["instructions"] = workspace.codex_reads_instructions(path)
    except Exception as exc:                        # noqa: BLE001
        state["codex_hooks"]["instructions"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    try:                                            # and without this its sandbox cannot move an arm
        state["codex_hooks"]["arms"] = workspace.codex_can_run_arms(path)
    except Exception as exc:                        # noqa: BLE001
        state["codex_hooks"]["arms"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    try:                                            # the operator cannot read a member's ~/.codex: say it here
        record = ROOT / "state" / "codex_hooks" / f"{member}.json"
        record.parent.mkdir(exist_ok=True)
        record.write_text(json.dumps({"when": time.strftime("%Y-%m-%d %H:%M"), **state["codex_hooks"]}) + "\n")
    except OSError:
        pass

    # SSH puts a requested command here; without one the member gets a shell.
    requested = command or os.environ.get("SSH_ORIGINAL_COMMAND", "")
    # A requested command is usually a program speaking a protocol on stdout — the
    # MCP server, above all — and a banner there would be the first line of its
    # stream. Greetings are for people at a shell.
    if not requested:
        seen = path.parent / ".briefed"
        if not seen.exists() or GUIDE_VERSION not in seen.read_text():
            # The first time, only how to start the agent; the agent reads the rest.
            # Any directive still reaches it, riding on its first tool result.
            print(first_run_guide(member, path))
            seen.write_text(f"{time.time()} {GUIDE_VERSION}\n")
        else:
            print(briefing(member, path, state))
        try:                                            # where their records are kept, and can be read
            from hub import offload
            archive_note = offload.archive_note(member)
            if archive_note:
                print(archive_note + "\n")
        except Exception:                               # noqa: BLE001 - a note, never a reason not to log in
            pass
        try:                                            # code of theirs the lab cannot see (hub/strays.py)
            from hub import strays
            stray_note = strays.note(member)
            if stray_note:
                print(stray_note + "\n")
        except Exception:                               # noqa: BLE001 - a note, never a reason not to log in
            pass
        if state.get("unhidden"):                       # said, so that nobody wonders where the line went
            print(f"  Lines that hid an area or a unit from git were taken out of your ignore lists: "
                  f"{', '.join(state['unhidden'])}. The lab shares what is in your workspace whatever git "
                  f"ignores (hub/promote.py sweep).\n")

    environment = {**os.environ, "WETROBO_MEMBER": member,
                   "WETROBO_WORKSPACE": str(path),
                   # where the hub is. A workspace is in the member's home, not under the hub, so a script or a
                   # test there cannot find the hub by looking above itself: the shared code reads these names
                   # first, and `import hub...` works from any folder (2026-12-02: 22 of the common tree's test
                   # files failed in a workspace only for this).
                   "WETROBO_HUB": str(ROOT), "WETROBO_HUB_ROOT": str(ROOT),
                   "PYTHONPATH": os.pathsep.join(filter(None, [os.environ.get("PYTHONPATH"), str(ROOT)]))}
    # The lab's long-lived agent holds the operator's unlocked cluster key. A member's
    # agent that ran `ssh cluster06` would otherwise go in as the operator without
    # anyone deciding it should. This removes the accident, not the possibility: on
    # a shared Unix account the socket is still readable. Separate accounts fix that.
    environment.pop("SSH_AUTH_SOCK", None)
    environment.pop("SSH_AGENT_PID", None)
    # Codex's sandbox only starts with the bubblewrap the AppArmor profile allows.
    from hub import agentenv
    environment["PATH"] = agentenv.agent_env()["PATH"]
    argv = shlex.split(requested) if requested else [os.environ.get("SHELL", "/bin/bash"), "-l"]
    # A command sent without a terminal (an editor's installer, the MCP server, scp) gets a process
    # group of its own, so that an installer can be ended with everything it started. Anything with a
    # terminal — a person's shell, `ssh -t ... codex` — stays in the terminal's foreground group and is
    # never ended: there the server is removed and the message printed, and the person carries on.
    headless = bool(requested) and not sys.stdin.isatty()
    child = subprocess.Popen(argv, cwd=str(path), env=environment, start_new_session=headless)
    watcher = watch_editor_servers(member, child, end_child=headless)
    try:
        code = child.wait()
    except KeyboardInterrupt:                       # as subprocess.run did: the command does not outlive us
        child.kill()
        child.wait()
        raise
    watcher.stop.set()
    watcher.join(timeout=5)
    members.share_own(member)
    if getattr(child, "editor_server_refused", False):
        refuse_editor_servers(member)               # whatever the installer wrote while it was ending
        return 1
    return code


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)

    one = sub.add_parser("invite")
    one.add_argument("--member", required=True)
    one.add_argument("--key", required=True, help="the member's public key, in quotes")
    one.add_argument("--host", default=THIS_HOST,
                     help="how the member reaches this machine (a Tailscale name works)")

    three = sub.add_parser("guide")
    three.add_argument("--member", required=True)

    two = sub.add_parser("enter")
    two.add_argument("--member", required=True)
    two.add_argument("--command", default="")

    args = parser.parse_args()
    if args.action == "guide":
        print(first_run_guide(args.member, workspace.workspace_dir(args.member)))
        return 0
    if args.action == "invite":
        result = invite(args.member, args.key, args.host)
        print(json.dumps(result, indent=2))
        return 0
    return enter(args.member, args.command)


if __name__ == "__main__":
    raise SystemExit(main())
