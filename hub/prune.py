"""Deletes the local copy of anything the lab server already has, and nothing else.

The shipper stages a redacted copy of everything it sends, and that staging tree
grows without limit — two gigabytes of it by the first week. Clearing it is safe
only if the archive really holds the file, so this checks rather than assumes: it
asks the server for a checksum of every file it is about to delete, compares, and
removes only the ones that match byte for byte. Anything missing, truncated, or
different is kept and reported.

    python3 hub/prune.py --dry-run        # what would go, and what would not
    python3 hub/prune.py                  # delete the verified copies
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import shipper  # noqa: E402

STAGE = ROOT / "state" / "outbox"


def local_digests(stage: Path) -> dict[str, tuple[str, int]]:
    out: dict[str, tuple[str, int]] = {}
    for path in sorted(stage.rglob("*")):
        if not path.is_file() or path.name == "MANIFEST.json":
            continue
        digest = hashlib.md5()                      # matching the server's md5sum
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
        out[str(path.relative_to(stage))] = (digest.hexdigest(), path.stat().st_size)
    return out


def remote_digests(destination: str, timeout_s: float, names: list[str]) -> dict[str, str]:
    """One connection, checksumming only the files staged here.

    It used to checksum the whole archive; once that grew past what 15 minutes can
    read, every cycle timed out, nothing was pruned, and the disk filled to 1.5 GB
    free (2026-10-23).
    """
    host, _, remote_root = destination.partition(":")
    command = f"cd {remote_root} 2>/dev/null && xargs -0 -r md5sum 2>/dev/null"
    probe = subprocess.run(["ssh", "-o", "BatchMode=yes", host, command],
                           input="\0".join(f"./{n}" for n in names),
                           capture_output=True, text=True, timeout=timeout_s, check=False,
                           env=shipper.ssh_env())
    if probe.returncode != 0 and not probe.stdout:
        raise RuntimeError(f"could not read the archive on {host}: "
                           f"{(probe.stderr or '').strip()[:200]}")
    digests = {}
    for line in probe.stdout.splitlines():
        checksum, _, name = line.partition("  ")
        if checksum and name:
            digests[name.lstrip("./")] = checksum
    return digests


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    from hub import registry
    parser.add_argument("--destination", default=registry.site_value("archive", "destination"),
                        help='default: site/registry/site.json "archive" "destination"')
    parser.add_argument("--stage", type=Path, default=STAGE)
    parser.add_argument("--timeout-s", type=float, default=900.0)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--restore", default="",
                        help="bring a deleted Codex session back from the archive, by id")
    parser.add_argument("--interval-s", type=float, default=0.0,
                        help="keep running, pruning this often; 0 means one pass")
    args = parser.parse_args()
    if not args.destination:
        print('no archive is set for this lab: site/registry/site.json "archive" "destination", or --destination',
              file=sys.stderr)
        return 2

    if args.restore:
        print(json.dumps(restore_session(args.restore, args.destination), indent=2))
        return 0
    if args.interval_s:
        while True:
            try:
                prune_once(args)
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                # The lab gateway is not always up. Nothing is deleted on a cycle
                # that could not read the archive, and the next cycle tries again.
                print(json.dumps({"unix_s": round(time.time(), 1),
                                  "skipped": str(exc)[:200]}), flush=True)
            time.sleep(args.interval_s)

    return prune_once(args)


SESSIONS = Path.home() / ".codex" / "sessions"
SESSION_LABEL = "codex-sessions"
# A session someone means to resume must still be here when they come back to it:
# Codex cannot resume from the archive. So local copies stay for two weeks of quiet,
# and go sooner only when the disk actually needs the room — oldest first, and never
# one touched in the last three days.
KEEP_IDLE_DAYS = 14.0
NEVER_BEFORE_DAYS = 3.0
PRESSURE_FREE_GB = 10.0
PRESSURE_TARGET_GB = 12.0


def delete_archived_sessions(dry_run: bool) -> dict:
    """Remove local Codex sessions the archive holds, on the schedule above.

    A file is a candidate only if the shipper confirmed sending exactly this version
    (same size and modification time as when the server's checksum matched).
    """
    from hub import disk
    shipped = shipper.load_shipped()
    candidates = []
    if SESSIONS.is_dir():
        for path in SESSIONS.rglob("*.jsonl"):
            try:
                stat = path.stat()
            except OSError:
                continue
            rel = f"{SESSION_LABEL}/{path.relative_to(SESSIONS)}"
            if shipped.get(rel) != [stat.st_size, int(stat.st_mtime)]:
                continue                            # not confirmed in this version
            idle_days = (time.time() - stat.st_mtime) / 86400.0
            if idle_days >= NEVER_BEFORE_DAYS:
                candidates.append((idle_days, path, rel, stat.st_size))
    candidates.sort(reverse=True)                   # longest idle first

    free = disk.free_gb()
    pressure = free < PRESSURE_FREE_GB
    deleted, freed = [], 0
    for idle_days, path, rel, size in candidates:
        due = idle_days >= KEEP_IDLE_DAYS
        needed = pressure and (free + freed / 1e9) < PRESSURE_TARGET_GB
        if not (due or needed):
            continue
        if not dry_run:
            path.unlink(missing_ok=True)
        deleted.append(rel)
        freed += size
    if not dry_run:
        for directory in sorted((p for p in SESSIONS.rglob("*") if p.is_dir()),
                                key=lambda p: len(p.parts), reverse=True):
            try:
                directory.rmdir()
            except OSError:
                pass
    return {"deleted": len(deleted), "freed_gb": round(freed / 1e9, 2),
            "disk_pressure": pressure, "archived_but_kept": len(candidates) - len(deleted),
            "dry_run": dry_run}


def restore_session(session_id: str, destination: str) -> dict:
    """Bring a deleted session back from the archive, so it can be resumed.

    The archive's copy is the redacted one: secrets read [REDACTED:...]. Everything
    else — the conversation, the tool calls — is as it was.
    """
    host, _, remote_root = destination.partition(":")
    remote_root = remote_root.rstrip("/")
    found = subprocess.run(["ssh", "-o", "BatchMode=yes", host,
                            f"cd {remote_root}/{SESSION_LABEL} && "
                            f"find . -name '*{session_id}*.jsonl' | head -1"],
                           capture_output=True, text=True, timeout=60, env=shipper.ssh_env())
    rel = found.stdout.strip().lstrip("./")
    if not rel:
        return {"restored": False, "error": f"no archived session matching {session_id}"}
    target = SESSIONS / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("wb") as sink:
        got = subprocess.run(["ssh", "-o", "BatchMode=yes", host,
                              f"cat {remote_root}/{SESSION_LABEL}/{rel}"],
                             stdout=sink, timeout=3600, env=shipper.ssh_env())
    if got.returncode != 0:
        target.unlink(missing_ok=True)
        return {"restored": False, "error": "copy from the archive failed"}
    return {"restored": True, "path": str(target),
            "note": "secrets in it read [REDACTED:...]; resume it with codex resume"}


def prune_once(args) -> int:
    if not args.stage.is_dir():
        print(json.dumps({"nothing_to_do": f"{args.stage} does not exist"}))
        return 0

    started = time.time()
    local = local_digests(args.stage)
    remote = remote_digests(args.destination, args.timeout_s, sorted(local))

    verified, kept = [], []
    for name, (checksum, size) in local.items():
        if remote.get(name) == checksum:
            verified.append((name, size))
        else:
            kept.append({"file": name, "size": size,
                         "reason": "not in the archive" if name not in remote
                                   else "archive copy differs"})

    freed = sum(size for _, size in verified)
    if not args.dry_run:
        # Verified on the server byte for byte: record it as shipped, so the shipper
        # does not stage and send it again because the local copy is gone.
        staged_index = json.loads(shipper.INDEX.read_text()) if shipper.INDEX.is_file() else {}
        shipped = shipper.load_shipped()
        for name, _ in verified:
            if name in staged_index:
                shipped[name] = staged_index[name]
        shipper.save_shipped(shipped)
        for name, _ in verified:
            (args.stage / name).unlink(missing_ok=True)
        for directory in sorted((p for p in args.stage.rglob("*") if p.is_dir()),
                                key=lambda p: len(p.parts), reverse=True):
            try:
                directory.rmdir()                   # only succeeds when empty
            except OSError:
                pass

    print(json.dumps({
        "destination": args.destination,
        "checked": len(local),
        "verified_in_archive": len(verified),
        "deleted": 0 if args.dry_run else len(verified),
        "freed_mb": round(freed / 1e6, 1),
        "kept": kept[:20],
        "kept_total": len(kept),
        "seconds": round(time.time() - started, 1),
        "note": "a kept file is one the archive does not have, or has differently; "
                "it stays here and ships again on the next cycle",
    }, indent=2), flush=True)
    sessions = delete_archived_sessions(args.dry_run)
    print(json.dumps({"archived_sessions": sessions}), flush=True)
    (ROOT / "state" / "prune.json").write_text(json.dumps(
        {"unix_s": time.time(), "verified": len(verified), "kept": len(kept),
         "freed_mb": round(freed / 1e6, 1), "archived_sessions": sessions},
        indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
