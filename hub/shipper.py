"""Ship what this lab PC produces to the lab server, continuously.

Authorised by the lab on 2026-10-02: destination `cluster06:~/wetrobo-archive/ — the same
home, reached through the login node since 2026-10-12: compute nodes refuse SSH without
an active Slurm job (pam_slurm_adopt), so the archive only worked while a job ran there.
Original note: `cluster06:~/wetrobo-archive/firstbench/`,
session transcripts included, archive readable by everyone in the lab.

What goes: the hub's own state and status files, task artifacts, and the session
transcripts — Codex rollouts and Claude Code conversations — because the next paper
publishes the agent logs and because a machine that dies should not take the record
with it.

Secrets do not go. Every text file passes through a redactor before it leaves this
machine: anything with the shape of an API key, bearer token, JWT or
`password = ...` assignment becomes a marker naming what was removed, and the
original stays local. Lease tokens and credential env files are never copied at
all. Binary files (images, depth arrays, hdf5) are copied unchanged.
"""
from __future__ import annotations

import argparse
import json
import shlex
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # run as a script by the supervisor; hub.* must import
STATE = ROOT / "state"
STAGE = STATE / "outbox"

TEXT_SUFFIXES = {".json", ".jsonl", ".md", ".txt", ".log", ".yaml", ".yml", ".toml", ".csv"}
NEVER_COPY = {".token", ".pem", ".key"}
NEVER_COPY_NAMES = {"typesafe.env", "auth.json", ".env", "credentials.json"}
NEVER_COPY_DIRS = {".gpu", ".ssh"}   # members' own cluster keys stay here

SECRET_PATTERNS = [
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), "OPENAI_KEY"),
    (re.compile(r"\bapikey_[A-Za-z0-9_]{16,}"), "API_KEY"),
    (re.compile(r"(?:Bearer|bearer)\s+[A-Za-z0-9._\-]{20,}"), "BEARER_TOKEN"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}"), "GITHUB_TOKEN"),
    (re.compile(r"\bey[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"), "JWT"),
    (re.compile(r"(?i)\b(?:api[_-]?key|secret|password|passwd|token)\s*[:=]\s*[\"']?"
                r"[A-Za-z0-9._\-]{16,}"), "CREDENTIAL_ASSIGNMENT"),
    # A human telling an agent a secret in prose: "the passphrase is X", and the same said in Japanese.
    # No assignment operator, so the rule above misses it; the whole remainder of the
    # line goes, because a passphrase spoken this way is usually followed by nothing
    # that needs keeping.
    (re.compile(r"(?i)(pass\s?phrase|passphrase|パスフレーズ|パスワード|合言葉)"
                r"[^\n]{0,20}?[はがのwa:= ]\s*\S[^\n]*"), "SPOKEN_PASSPHRASE"),
]


def redact(text: str) -> tuple[str, dict[str, int]]:
    counts: dict[str, int] = {}
    for pattern, label in SECRET_PATTERNS:
        text, n = pattern.subn(f"[REDACTED:{label}]", text)
        if n:
            counts[label] = counts.get(label, 0) + n
    return text, counts


def sources(extra: list[str]) -> list[tuple[str, Path]]:
    home = Path.home()
    candidates = [
        ("hub-state", STATE),
        ("codex-sessions", home / ".codex/sessions"),
        ("claude-projects", home / ".claude/projects"),
    ]
    # Members with accounts of their own keep their sessions in their own homes. The
    # archive keeps those too; the account setup shares exactly that directory with
    # the operator's group and nothing else of theirs.
    try:
        import grp
        import pwd
        operator = pwd.getpwuid(os.getuid()).pw_name
        for member in grp.getgrnam("wetrobo").gr_mem:
            if member == operator:
                continue                       # already sent as codex-sessions
            sessions = Path(f"/home/{member}/.codex/sessions")
            if os.access(sessions, os.R_OK | os.X_OK):
                candidates.append((f"codex-sessions-{member}", sessions))
    except KeyError:
        pass                                   # no member accounts yet
    # Members' workspaces: the code they write, and the images their agents make and
    # look at (an agent's session refers to them by path, so a session without them
    # is half a record). Shared-account members work under the hub; members with
    # their own account under their home, which the account setup opens to the
    # operator's group. Text is redacted like everything else; images go byte for byte.
    candidates.append(("workspaces", ROOT / "workspaces"))
    try:
        import grp
        for member in grp.getgrnam("wetrobo").gr_mem:
            own = Path(f"/home/{member}/wetrobo")
            if member != Path.home().name and os.access(own, os.R_OK | os.X_OK):
                candidates.append((f"workspace-{member}", own))
    except KeyError:
        pass
    candidates += [(Path(p).expanduser().name, Path(p).expanduser()) for p in extra]
    return [(label, path) for label, path in candidates if path.exists()]


def excluded(path: Path) -> bool:
    if NEVER_COPY_DIRS.intersection(path.parts):
        return True                      # a member's own cluster key never leaves here
    if path.suffix in NEVER_COPY or path.name in NEVER_COPY_NAMES:
        return True
    if path.name.endswith(".tmp") or "outbox" in path.parts:
        return True
    return False


INDEX = STATE / "outbox_index.json"
# What the server is known to hold, by source stamp. Kept apart from INDEX, which
# only says what was staged: a cycle that failed to send must be retried, and a
# staged copy the pruner removed after verifying it must not be sent again.
SHIPPED = STATE / "shipped_index.json"


def load_shipped() -> dict:
    try:
        return json.loads(SHIPPED.read_text())
    except (OSError, ValueError):
        return {}


def save_shipped(shipped: dict) -> None:
    tmp = SHIPPED.with_name(SHIPPED.name + ".tmp")
    tmp.write_text(json.dumps(shipped))
    os.replace(tmp, SHIPPED)


def stage(pairs: list[tuple[str, Path]], max_bytes: int) -> dict:
    """Mirror into state/outbox, redacting text on the way.

    Incremental: a file is re-copied only when its size or mtime changed since the
    last pass. The session rollouts run to gigabytes, and re-copying them every
    five minutes would cost more than the shipping does.
    """
    try:
        index = json.loads(INDEX.read_text())
    except (OSError, ValueError):
        index = {}
    shipped = load_shipped()
    fresh: dict[str, list] = {}
    written: list[str] = []
    redactions: dict[str, int] = {}
    files = skipped = too_big = unchanged = 0
    large: list[tuple[str, Path, list]] = []
    total = 0
    for label, root in pairs:
        for src in sorted(root.rglob("*")):
            if not src.is_file() or src.is_symlink():
                continue
            if excluded(src):
                skipped += 1
                continue
            try:
                size = src.stat().st_size
            except OSError:
                skipped += 1
                continue
            if size > max_bytes:
                # Too large to stage a copy of; streamed separately (ship_large).
                too_big += 1
                large.append((f"{label}/{src.relative_to(root)}", src,
                              [size, int(src.stat().st_mtime)]))
                fresh[f"{label}/{src.relative_to(root)}"] = [size, int(src.stat().st_mtime)]
                continue
            rel = f"{label}/{src.relative_to(root)}"
            stamp = [size, int(src.stat().st_mtime)]
            dst = STAGE / label / src.relative_to(root)
            fresh[rel] = stamp
            # Unchanged if the staged copy is current, or if the server already holds
            # this exact version and the pruner cleared the local copy.
            if (index.get(rel) == stamp and dst.is_file()) or shipped.get(rel) == stamp:
                unchanged += 1
                total += size
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                if src.suffix.lower() in TEXT_SUFFIXES:
                    text, counts = redact(src.read_text(errors="replace"))
                    for key, n in counts.items():
                        redactions[key] = redactions.get(key, 0) + n
                    dst.write_text(text)
                else:
                    shutil.copy2(src, dst)
                files += 1
                written.append(rel)
                total += size
            except OSError:
                skipped += 1
    for rel in set(index) - set(fresh):           # gone at the source, gone here
        stale = STAGE / rel
        if stale.is_file():
            stale.unlink()
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    INDEX.write_text(json.dumps(fresh))

    manifest = {"staged_unix_s": time.time(), "changed": written, "files_written": files,
                "files_unchanged": unchanged, "bytes": total, "skipped": skipped,
                "too_big": too_big, "large": large, "redactions": redactions,
                "sources": {label: str(path) for label, path in pairs}}
    STAGE.mkdir(parents=True, exist_ok=True)
    (STAGE / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, default=str))
    return manifest


AGENT_SOCK = Path.home() / ".ssh/agent.sock"


def ssh_env() -> dict:
    """Use the lab's long-lived agent socket when the caller has none of its own.

    The shipper runs as a supervised child with no login session, so it inherits
    no agent; the desktop keyring's socket also dies with the desktop. A dedicated
    agent at a fixed path survives both.
    """
    env = dict(os.environ)
    if AGENT_SOCK.exists() and not env.get("SSH_AUTH_SOCK", "").endswith("agent.sock"):
        env["SSH_AUTH_SOCK"] = str(AGENT_SOCK)
    return env


def ship(destination: str, dry_run: bool, changed: list[str] | None = None) -> dict:
    """Send the staged tree.

    rsync when the far side has it; otherwise a tar stream over ssh, because the
    lab server has tar and ssh but no rsync and no sftp-server. Either way only
    the files the staging pass rewrote are sent — the rest are already there.
    """
    host, _, remote_dir = destination.partition(":")
    started = time.monotonic()
    env = ssh_env()

    if shutil.which("rsync"):
        try:
            probe = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20",
                                    host, "command -v rsync >/dev/null"], env=env,
                                   capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            # The lab gateway is down. This used to escape and kill the shipper,
            # which the supervisor restarted every ten seconds — a hundred times in
            # one outage, each one another login attempt at the gateway.
            return {"ok": False, "transport": "none", "seconds": 60.0,
                    "error": f"{host} did not answer; will retry next cycle"}
        if probe.returncode == 0:
            cmd = ["rsync", "-az", "--partial", "--chmod=D755,F644"]
            if dry_run:
                cmd.append("--dry-run")
            cmd += [f"{STAGE}/", destination]
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True,
                                      timeout=1800, env=env)
            except subprocess.TimeoutExpired:
                return {"ok": False, "seconds": 1800.0, "error": "rsync timed out",
                        "transport": "rsync"}
            return {"ok": proc.returncode == 0, "transport": "rsync",
                    "seconds": round(time.monotonic() - started, 1),
                    "error": proc.stderr.strip()[-400:] if proc.returncode else None}

    files = changed if changed is not None else ["."]
    if not files:
        return {"ok": True, "transport": "tar+ssh", "seconds": 0.0,
                "error": None, "sent_files": 0}
    if dry_run:
        return {"ok": True, "transport": "tar+ssh (dry run)", "sent_files": len(files),
                "seconds": round(time.monotonic() - started, 1), "error": None}
    remote = remote_dir or "~/wetrobo-archive/"
    pipeline = (f"tar -C {STAGE} -czf - --files-from=- | "
                f"ssh -o BatchMode=yes {host} "
                f"'mkdir -p {remote} && tar -C {remote} -xzf - && chmod -R a+rX {remote}'")
    try:
        proc = subprocess.run(["bash", "-c", pipeline], input="\n".join(files) + "\n",
                              capture_output=True, text=True, timeout=1800, env=env)
    except subprocess.TimeoutExpired:
        return {"ok": False, "seconds": 1800.0, "error": "tar stream timed out",
                "transport": "tar+ssh"}
    return {"ok": proc.returncode == 0, "transport": "tar+ssh", "sent_files": len(files),
            "seconds": round(time.monotonic() - started, 1),
            "error": proc.stderr.strip()[-400:] if proc.returncode else None}


QUIET_BEFORE_LARGE_S = 1800.0

# Photos, video and recordings: the lab's raw evidence, most of it in no git
# repository at all. Binary, so there is nothing to redact, and too much of it to
# stage a copy of on this disk — it goes straight from the source into a tar stream,
# and each file counts as backed up only when the server's checksum matches. Nothing
# is deleted here. Images people upload to their own sessions are not included:
# the archive is readable by the whole lab.
MEDIA_SUFFIXES = {".jpg", ".jpeg", ".png", ".gif", ".heic", ".webp", ".tif", ".tiff",
                  ".mp4", ".mov", ".avi", ".webm", ".mkv", ".hdf5", ".h5", ".npz",
                  ".npy", ".bag", ".pdf"}
MEDIA_BATCH_BYTES = 500e6
MEDIA_ERRORS: list[str] = []
MEDIA_BUDGET_BYTES = 3e9          # per cycle, so a first backup spreads over cycles


def media_sources() -> list[tuple[str, Path]]:
    home = Path.home()
    wanted = [
        ("media/robot-data", home / "src/google/robot/data"),
        ("media/robot-teleop", home / "src/google/robot/teleop_demonstrations"),
        ("media/robot-teleop-agentic", home / "src/google/robot/teleop_demonstrations_agentic"),
        ("media/labB", home / "src/google/wetrobo-labB"),
        ("media/labB-door", home / "src/google/wetrobo-labB-door"),
        ("media/trials", home / "wetrobo_trials"),
        ("media/paper", home / "wetrobo_paper"),
        ("media/codex-images", home / ".codex/generated_images"),
    ]
    return [(label, path) for label, path in wanted if path.exists()]


def _remote(path: str) -> str:
    """Quote a remote path but leave a leading ~/ for the remote shell to expand."""
    return "~/" + shlex.quote(path[2:]) if path.startswith("~/") else shlex.quote(path)


def _send_media_batch(host: str, remote_dir: str, root: Path, batch: list) -> list[str]:
    names = [str(item[0]) for item in batch]
    local = {}
    for name in names:
        digest = hashlib.md5()
        with (root / name).open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        local[name] = digest.hexdigest()
    # One list file per batch: a fixed name let two processes overwrite each
    # other's list, and tar then sent files from the wrong tree.
    import tempfile
    handle, listing_name = tempfile.mkstemp(prefix=".media_batch.", dir=str(STATE))
    os.close(handle)
    listing = Path(listing_name)
    listing.write_bytes(b"\0".join(n.encode() for n in names) + b"\0")
    try:
        return _ship_listed(host, remote_dir, root, names, local, listing)
    finally:
        listing.unlink(missing_ok=True)


def _ship_listed(host: str, remote_dir: str, root: Path, names: list, local: dict,
                 listing: Path) -> list[str]:
    pipeline = (f"tar -C {shlex.quote(str(root))} --null -T {shlex.quote(str(listing))} -cf - | "
                f"ssh -o BatchMode=yes {host} "
                f"{shlex.quote(f'mkdir -p {_remote(remote_dir)} && tar -C {_remote(remote_dir)} -xf - && chmod -R a+rX {_remote(remote_dir)}')}")
    sent = subprocess.run(["bash", "-c", "set -o pipefail; " + pipeline], capture_output=True,
                          timeout=7200, env=ssh_env())
    if sent.returncode != 0:
        MEDIA_ERRORS.append(sent.stderr.decode(errors="replace").strip()[-300:])
        return []
    check = subprocess.run(["ssh", "-o", "BatchMode=yes", host,
                            f"cd {_remote(remote_dir)} && xargs -0 md5sum --"],
                           input=listing.read_bytes(), capture_output=True, timeout=3600,
                           env=ssh_env())
    remote = {}
    for line in check.stdout.decode(errors="replace").splitlines():
        checksum, _, name = line.partition("  ")
        remote[name] = checksum
    return [name for name in names if remote.get(name) == local[name]]


def mirror_media(destination: str, shipped: dict) -> dict:
    host, _, remote_root = destination.partition(":")
    remote_root = remote_root.rstrip("/")
    sent_files = sent_bytes = failed = 0
    for label, root in media_sources():
        pending = []
        for src in root.rglob("*"):
            if src.suffix.lower() not in MEDIA_SUFFIXES or not src.is_file() or src.is_symlink():
                continue
            if ".git" in src.parts or excluded(src):
                continue
            stat = src.stat()
            rel = f"{label}/{src.relative_to(root)}"
            stamp = [stat.st_size, int(stat.st_mtime)]
            if shipped.get(rel) == stamp or time.time() - stat.st_mtime < 300:
                continue                       # already there, or still being written
            pending.append((src.relative_to(root), rel, stamp, stat.st_size))
        batch, size = [], 0
        for item in pending + [None]:
            if item is not None and (not batch or size + item[3] <= MEDIA_BATCH_BYTES):
                batch.append(item)
                size += item[3]
                continue
            if batch:
                ok = set(_send_media_batch(host, f"{remote_root}/{label}", root, batch))
                for name, rel, stamp, nbytes in batch:
                    if str(name) in ok:
                        shipped[rel] = stamp
                        sent_files += 1
                        sent_bytes += nbytes
                    else:
                        failed += 1
                save_shipped(shipped)
            if sent_bytes >= MEDIA_BUDGET_BYTES:
                return {"media_sent": sent_files, "media_gb": round(sent_bytes / 1e9, 2),
                        "media_failed": failed, "media_more_next_cycle": True}
            batch, size = ([item], item[3]) if item is not None else ([], 0)
    return {"media_sent": sent_files, "media_gb": round(sent_bytes / 1e9, 2),
            "media_failed": failed, "media_more_next_cycle": False}


def is_binary(src: Path) -> bool:
    """Not text: a NUL byte in its first 64 kB (a git pack, a model, an archive). Text has none."""
    if src.suffix.lower() in TEXT_SUFFIXES:
        return False
    try:
        with src.open("rb") as handle:
            return b"\0" in handle.read(1 << 16)
    except OSError:
        return False


def large_stamp(src: Path, stamp: list) -> list:
    """What shipped_index.json holds for a file ship_large sent. A binary one carries "raw": until 2026-12-06 they
    were decoded as text on the way (every invalid byte replaced), so the archive's copies of the git packs in a
    workspace were not the files; without the marker those would never be sent again."""
    return stamp + ["raw"] if is_binary(src) else stamp


def ship_large(rel: str, src: Path, destination: str, timeout_s: float = 7200.0) -> dict:
    """Send one file too big to stage, redacting it on the way, with no local copy.

    Session transcripts reach gigabytes, and this machine cannot hold a second copy
    of one. The file is redacted line by line straight into the SSH connection; the
    server reports the checksum of what it received, and the file counts as archived
    only if that matches the checksum of what was sent. A binary file goes byte for
    byte (there is nothing in it to redact, and decoding it as text corrupts it).
    """
    host, _, remote_root = destination.partition(":")
    remote_root = remote_root.rstrip("/") or "~/wetrobo-archive"
    remote = f"{remote_root}/{rel}"
    remote_dir = remote.rsplit("/", 1)[0]
    command = (f"mkdir -p {shlex.quote(remote_dir)} && cat > {shlex.quote(remote)}.part && "
               f"mv {shlex.quote(remote)}.part {shlex.quote(remote)} && "
               f"chmod a+r {shlex.quote(remote)} && md5sum {shlex.quote(remote)}")
    command = command.replace("'~/", "~/'")          # let the remote shell expand ~
    digest = hashlib.md5()
    redactions: dict[str, int] = {}
    proc = subprocess.Popen(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20",
                             host, command], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=ssh_env())
    try:
        if is_binary(src):
            with src.open("rb") as handle:
                for data in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(data)
                    proc.stdin.write(data)
        else:
            with src.open("r", errors="replace") as handle:
                for line in handle:
                    text, counts = redact(line)
                    for key, n in counts.items():
                        redactions[key] = redactions.get(key, 0) + n
                    data = text.encode()
                    digest.update(data)
                    proc.stdin.write(data)
        proc.stdin.close()
        proc.wait(timeout=timeout_s)
        out, err = proc.stdout.read(), proc.stderr.read()
    except (OSError, subprocess.TimeoutExpired) as exc:     # a broken pipe, or the file moved away meanwhile
        proc.kill()
        return {"ok": False, "file": rel, "error": f"{type(exc).__name__}"}
    remote_sum = out.decode().split()[0] if out else ""
    ok = proc.returncode == 0 and remote_sum == digest.hexdigest()
    return {"ok": ok, "file": rel, "bytes": src.stat().st_size if src.exists() else None, "redactions": redactions,
            "error": None if ok else (err.decode().strip()[-200:] or "checksum mismatch")}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    from hub import registry
    parser.add_argument("--destination", default=registry.site_value("archive", "destination"),
                        help='default: site/registry/site.json "archive" "destination"')
    parser.add_argument("--interval-s", type=float, default=300.0)
    parser.add_argument("--extra", action="append", default=[])
    parser.add_argument("--max-file-mb", type=float, default=200.0)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.destination:
        print('no archive is set for this lab: site/registry/site.json "archive" "destination", or --destination',
              file=sys.stderr)
        return 2
    args.destination = args.destination.rstrip("/") + "/"

    failures = 0
    while True:
        from hub import disk
        if disk.free_gb() < disk.STAGE_MIN_GB:
            # Staging writes a copy of everything that changed; on a nearly full
            # disk that copy is what fills it. Wait for room instead.
            print(json.dumps({"unix_s": time.time(), "ok": False,
                              "error": f"only {disk.free_gb():.1f} GB free; staging skipped"}),
                  flush=True)
            time.sleep(args.interval_s)
            continue
        manifest = stage(sources(args.extra), int(args.max_file_mb * 1e6))
        manifest.pop("changed")
        staged_index = json.loads(INDEX.read_text()) if INDEX.is_file() else {}
        shipped = load_shipped()
        pending = sorted(rel for rel, stamp in staged_index.items()
                         if shipped.get(rel) != stamp and (STAGE / rel).is_file())
        result = ship(args.destination, args.dry_run, pending)
        if result.get("ok") and not args.dry_run:
            for rel in pending:
                shipped[rel] = staged_index[rel]
            save_shipped(shipped)
            (STATE / "first_sync_done").write_text(str(time.time()))
        manifest["pending_sent"] = len(pending) if result.get("ok") else 0

        # Files too large to stage go one at a time, once they have stopped growing:
        # an active multi-gigabyte session is sent when it settles, not every cycle.
        large_results = []
        if result.get("ok") and not args.dry_run:
            for rel, src, stamp in manifest.pop("large", []):
                try:
                    want = large_stamp(src, stamp)
                    if shipped.get(rel) == want:
                        continue
                    if time.time() - src.stat().st_mtime < QUIET_BEFORE_LARGE_S:
                        continue
                except OSError:
                    continue                   # gone since staging (moved to the archive by hub/offload.py)
                sent = ship_large(rel, src, args.destination)
                large_results.append({k: sent[k] for k in ("file", "ok", "error")})
                if sent["ok"]:
                    shipped[rel] = want
                    save_shipped(shipped)
        manifest.pop("large", None)
        if result.get("ok") and not args.dry_run:
            manifest.update(mirror_media(args.destination, shipped))
        manifest["large_sent"] = sum(1 for r in large_results if r["ok"])
        manifest["large_failed"] = [r for r in large_results if not r["ok"]][:3]
        report = {"unix_s": time.time(), "destination": args.destination,
                  "dry_run": args.dry_run, **manifest, **result}
        STATE.mkdir(parents=True, exist_ok=True)
        (STATE / "shipper.json").write_text(json.dumps(report, indent=2))
        print(json.dumps({k: report[k] for k in
                          ("unix_s", "files_written", "files_unchanged", "pending_sent",
                           "large_sent", "large_failed", "media_sent", "media_gb",
                           "media_failed", "media_more_next_cycle", "bytes",
                           "redactions", "ok", "seconds", "dry_run", "error") if k in report}),
              flush=True)
        if args.once:
            return 0 if result["ok"] else 1
        # Back off while the server is unreachable instead of knocking every cycle.
        failures = 0 if result.get("ok") else failures + 1
        time.sleep(args.interval_s * min(2 ** failures, 8))


if __name__ == "__main__":
    raise SystemExit(main())
