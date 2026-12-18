#!/usr/bin/env python3
"""Move this machine's system logs to the lab archive, deleting only verified copies. Run it with sudo.

/var/log/journal had reached 1.7 GB on firstbench when the disk filled and the recorder stopped (2026-12-06). The hub
moves its own records to the archive on its own (hub/offload.py), but it cannot read the system's logs, which
belong to root; so the operator runs this:

    sudo /usr/bin/python3 /home/user/src/google/wetrobo-hub/admin/archive_system_logs.py --dry-run
    sudo /usr/bin/python3 /home/user/src/google/wetrobo-hub/admin/archive_system_logs.py

What goes: the journal's closed files (journald is first asked to close the ones it is writing, journalctl
--rotate) and the text logs logrotate has already set aside (syslog.1, auth.log.2.gz, apt/history.log.1.gz, ...).
What is being written stays. A file is deleted here only when the archive's md5 matches it byte for byte;
state/offload/system-logs.jsonl lists every file moved.

Where: each run gets its own dated folder (logrotate renames syslog.2.gz to syslog.3.gz the next week, so names
repeat), under ~/wetrobo-archive-private/ on the archive machine, readable only by the operator's account there.
System logs name accounts, addresses and commands, and ~/wetrobo-archive/ is opened to the whole lab (the shipper
makes it readable after every send). Root reads the files; the account that ran sudo sends them, with its own key.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pwd
import re
import shlex
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _destination() -> str | None:
    """site/registry/site.json "archive" "system_logs": where this lab keeps its machine's logs (None: nowhere)."""
    try:
        return (json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("archive") or {}).get("system_logs")
    except (OSError, ValueError):
        return None


DESTINATION = _destination()
MANIFEST = ROOT / "state" / "offload" / "system-logs.jsonl"
BATCH_BYTES = 500e6
SET_ASIDE = re.compile(r"\.\d+(\.(gz|xz|bz2|zst))?$|\.old$")     # what logrotate leaves behind
SETTLE_S = 60.0                  # a text log rotated this recently may still get the writer's last lines


def candidates(log_dir: Path) -> list[Path]:
    """Closed journal files and set-aside text logs under log_dir; never a file still being written."""
    now = time.time()
    out = []
    for dirpath, _, filenames in os.walk(log_dir):
        for name in filenames:
            path = Path(dirpath) / name
            try:
                st = path.lstat()
            except OSError:
                continue
            if path.is_symlink() or not path.is_file():
                continue
            if "journal" in path.relative_to(log_dir).parts[:-1] and name.endswith(".journal"):
                if "@" in name:              # system@<id>.journal: closed by journald; system.journal is open
                    out.append(path)
                continue
            if name.endswith(".journal~") or (SET_ASIDE.search(name) and now - st.st_mtime > SETTLE_S):
                out.append(path)
    return sorted(out)


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _remote(path: str) -> str:
    return "~/" + shlex.quote(path[2:]) if path.startswith("~/") else shlex.quote(path)


def _as_sender(user: str | None) -> tuple[list[str], dict]:
    """The prefix that runs ssh as the account that called sudo, with that account's agent (the lab's long-lived
    socket, ~/.ssh/agent.sock); run without sudo, ssh runs as is."""
    env = dict(os.environ)
    if os.geteuid() != 0 or not user:
        return [], env
    home = pwd.getpwnam(user).pw_dir
    return ["runuser", "-u", user, "--", "env", f"SSH_AUTH_SOCK={home}/.ssh/agent.sock"], env


def archive(log_dir: Path, destination: str = DESTINATION, user: str | None = None, dry_run: bool = False,
            rotate: bool = True) -> dict:
    if rotate and not dry_run and os.geteuid() == 0:
        subprocess.run(["journalctl", "--rotate"], capture_output=True, timeout=120)
        time.sleep(1.0)
    files = candidates(log_dir)
    total = sum(p.stat().st_size for p in files)
    host, _, remote_root = destination.partition(":")
    remote_dir = f"{remote_root.rstrip('/')}/{time.strftime('%Y%m%d-%H%M%S')}"
    if dry_run:
        return {"files": len(files), "gb": round(total / 1e9, 2), "to": f"{host}:{remote_dir}",
                "largest": [str(p.relative_to(log_dir)) for p in sorted(files, key=lambda p: -p.stat().st_size)[:5]]}
    prefix, env = _as_sender(user)
    ssh = prefix + ["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", host]
    done = {"sent": 0, "deleted": 0, "freed_gb": 0.0, "kept": [], "errors": [], "to": f"{host}:{remote_dir}"}
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    batches, batch, size = [], [], 0
    for path in files:
        batch.append(path)
        size += path.stat().st_size
        if size >= BATCH_BYTES:
            batches.append(batch)
            batch, size = [], 0
    if batch:
        batches.append(batch)
    for batch in batches:
        names = [str(p.relative_to(log_dir)) for p in batch]
        with tempfile.NamedTemporaryFile("wb", delete=False) as listing:
            listing.write(b"\0".join(n.encode() for n in names) + b"\0")
        try:
            tar = subprocess.Popen(["tar", "-C", str(log_dir), "--null", "-T", listing.name, "-cf", "-"],
                                   stdout=subprocess.PIPE)
            sent = subprocess.run(ssh + [f"umask 077 && mkdir -p {_remote(remote_dir)} && "
                                         f"tar -C {_remote(remote_dir)} --no-same-owner -xf - && "
                                         f"chmod -R go-rwx {_remote(remote_dir)}"],
                                  stdin=tar.stdout, capture_output=True, timeout=7200, env=env)
            tar.stdout.close()
            tar.wait(timeout=600)
        finally:
            os.unlink(listing.name)
        if sent.returncode != 0 or tar.returncode != 0:
            done["errors"].append(f"send failed (ssh {sent.returncode}, tar {tar.returncode}): "
                                  f"{sent.stderr.decode(errors='replace')[-300:]}")
            continue
        done["sent"] += len(batch)
        check = subprocess.run(ssh + [f"cd {_remote(remote_dir)} && xargs -0 md5sum --"],
                               input="\0".join(names).encode(), capture_output=True, timeout=3600, env=env)
        remote = {}
        for line in check.stdout.decode(errors="replace").splitlines():
            digest, _, name = line.partition("  ")
            remote[name] = digest
        with MANIFEST.open("a") as log:
            for path, name in zip(batch, names):
                n, local = path.stat().st_size, _md5(path)
                if remote.get(name) != local:
                    done["kept"].append(name)
                    continue
                path.unlink()
                log.write(json.dumps({"path": str(path), "bytes": n, "md5": local,
                                      "remote": f"{host}:{remote_dir}/{name}", "unix_s": round(time.time())}) + "\n")
                done["deleted"] += 1
                done["freed_gb"] += n / 1e9
    if user and os.geteuid() == 0 and MANIFEST.exists():
        pw = pwd.getpwnam(user)
        os.chown(MANIFEST, pw.pw_uid, pw.pw_gid)          # the hub's account keeps owning its state
    done["freed_gb"] = round(done["freed_gb"], 2)
    return done


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dry-run", action="store_true", help="say what would go, and how much; move nothing")
    p.add_argument("--log-dir", type=Path, default=Path("/var/log"))
    p.add_argument("--destination", default=DESTINATION)
    p.add_argument("--user", default=os.environ.get("SUDO_USER"), help="who sends (default: who ran sudo)")
    p.add_argument("--no-rotate", action="store_true", help="leave the journal file being written alone")
    a = p.parse_args(argv)
    if a.log_dir == Path("/var/log") and os.geteuid() != 0:
        print("The system's logs belong to root: run this with sudo (see --help).", file=sys.stderr)
        return 2
    if not a.destination:
        print('No archive for system logs is set for this lab: site/registry/site.json "archive" "system_logs", '
              'or --destination.', file=sys.stderr)
        return 2
    out = archive(a.log_dir, a.destination, a.user, a.dry_run, rotate=not a.no_rotate)
    print(json.dumps(out, indent=2))
    return 1 if out.get("errors") else 0


if __name__ == "__main__":
    raise SystemExit(main())
