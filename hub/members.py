"""Members' work must stay readable by the operator's hub — checked, repaired where the
member's own process can repair it, and reported where it cannot.

What went wrong with member_n (2026-10-20): his workspace and his Codex sessions were
created by his own processes with private modes (0700/0600). A default ACL does not
help there — a file created 0600 gets an ACL mask of ---, which cancels the group
entry — so the review never read a single session of his and his work reached nobody.
And the hub's own processes had been restarted from a shell that predated the
operator joining wetrobo-ops, so even readable files would have been refused.

Three parts:
  * share_own(member)   run as the member (join.py, on every login and when the
                        session ends): group-read on ~/wetrobo and ~/.codex/sessions
  * check()             run by the operator's hub: which members cannot be read, and why
  * ensure_group()      the supervisor re-executes itself under wetrobo-ops when the
                        account is in the group but the process is not
"""
from __future__ import annotations

import grp
import os
import pwd
import subprocess
from pathlib import Path

OPS_GROUP = "wetrobo-ops"
MEMBERS_GROUP = "wetrobo"


def share_own(member: str | None = None) -> dict:
    """As the member: let the operator's group read the workspace and the sessions.
    Sign-in files (auth.json, config) are never touched."""
    home = Path.home()
    done = {}
    for path in (home / "wetrobo", home / ".codex" / "sessions"):
        if not path.exists():
            continue
        r = subprocess.run(["chmod", "-R", "g+rX", str(path)], capture_output=True, text=True)
        subprocess.run(["setfacl", "-R", "-m", f"g:{OPS_GROUP}:rX,m::rX", str(path)], capture_output=True)
        done[str(path)] = r.returncode == 0
    # The lab's offload (hub/offload.py --all, the operator's account) moves pictures, arrays and video to
    # the archive and deletes the copy here once the archive's checksum matches; deleting a file needs
    # write on its directory. So the operator's group gets rwx on the workspace's directories — not on
    # its files, and not inside .git — and new directories inherit it (operator, firstbench, 2026-12-01:
    # everyone's heavy files go to the archive on their own).
    work = home / "wetrobo"
    if work.is_dir():
        r = subprocess.run(["find", str(work), "-name", ".git", "-prune", "-o", "-type", "d", "-exec", "setfacl", "-m",
                            f"g:{OPS_GROUP}:rwx,m::rwx,d:g:{OPS_GROUP}:rwx,d:m::rwx", "{}", "+"],
                           capture_output=True, text=True)
        done[f"{work} (directories writable by {OPS_GROUP})"] = r.returncode == 0
        # Everyone in the lab reads everyone's work, finished or not (operator, 2026-12-01: a script kept in one
        # person's folder is knowledge the next person writes again): the members' group may pass through the
        # home and read the workspace. Sessions and sign-in files stay with the operator's group only.
        subprocess.run(["setfacl", "-m", f"g:{MEMBERS_GROUP}:x", str(home)], capture_output=True)
        r = subprocess.run(["setfacl", "-R", "-m", f"g:{MEMBERS_GROUP}:rX,d:g:{MEMBERS_GROUP}:rX", str(work)],
                           capture_output=True, text=True)
        done[f"{work} (readable by {MEMBERS_GROUP})"] = r.returncode == 0
    codex = home / ".codex"
    if codex.is_dir():
        subprocess.run(["chmod", "g+x", str(codex)], capture_output=True)
    return done


def members() -> list[str]:
    try:
        operator = pwd.getpwuid(os.getuid()).pw_name
        return [m for m in grp.getgrnam(MEMBERS_GROUP).gr_mem if m != operator]
    except KeyError:
        return []


def check() -> list[dict]:
    """For each member: can this process read their workspace and their newest session?"""
    out = []
    in_group = _in_ops_group()
    for m in members():
        home = Path(f"/home/{m}")
        rec = {"member": m, "process_has_ops_group": in_group}
        for label, path in (("workspace", home / "wetrobo"), ("sessions", home / ".codex" / "sessions")):
            try:
                if not path.exists():
                    rec[label] = "absent"
                    continue
                newest = None
                if label == "sessions":
                    files = sorted(path.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime)
                    newest = files[-1] if files else None
                target = newest or path
                with (open(target, "rb") if target.is_file() else os.scandir(target)):
                    pass
                rec[label] = "readable"
            except PermissionError:
                rec[label] = "NOT readable"
            except OSError as exc:
                rec[label] = f"error: {exc.strerror}"
        rec["ok"] = all(v in ("readable", "absent") for k, v in rec.items() if k in ("workspace", "sessions"))
        if not rec["ok"]:
            rec["fix"] = ("the member's next login fixes it (join.py runs members.share_own); or now, with sudo: "
                          f"sudo chmod -R g+rX /home/{m}/wetrobo /home/{m}/.codex/sessions && "
                          f"sudo setfacl -R -m g:{OPS_GROUP}:rX,m::rX /home/{m}/wetrobo /home/{m}/.codex/sessions"
                          + ("" if in_group else "; and restart the hub so its processes carry the group"))
        out.append(rec)
    return out


def report() -> list[dict]:
    """check(), and tell the operator once per problem."""
    problems = [r for r in check() if not r["ok"]]
    if problems:
        from hub import notes
        for r in problems:
            notes.post("members", f"[members] cannot read {r['member']}'s work "
                                  f"(workspace {r.get('workspace')}, sessions {r.get('sessions')}): {r['fix']}")
    return problems


def _in_ops_group() -> bool:
    try:
        return grp.getgrnam(OPS_GROUP).gr_gid in os.getgroups()
    except KeyError:
        return True


def ensure_group(argv: list[str]) -> None:
    """Re-execute this process under the ops group if the account has it and the process
    does not (a supervisor started from an old shell)."""
    try:
        g = grp.getgrnam(OPS_GROUP)
    except KeyError:
        return
    user = pwd.getpwuid(os.getuid()).pw_name
    if user in g.gr_mem and g.gr_gid not in os.getgroups() and not os.environ.get("WETROBO_SG_DONE"):
        os.environ["WETROBO_SG_DONE"] = "1"
        import shlex
        os.execvp("sg", ["sg", OPS_GROUP, "-c", shlex.join(argv)])
