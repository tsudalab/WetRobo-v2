"""Move heavy run media off this machine to the lab archive, deleting only verified copies.

A workspace's experiments keep every image, array and video a run produced; on
firstbench they reached 14 GB and the disk sat at 99% (2026-10-24). This sends the heavy
files (workspace.HEAVY: images, arrays, point clouds, video, archives) under a
directory to cluster, asks cluster for the md5 of each, and deletes the local file
only when it matches byte for byte. Code, JSON and text stay. Every file sent is
listed in state/offload/<label>.jsonl, and --restore brings files back.

    python3 hub/offload.py --member labowner --dry-run      # what would go, and how much
    python3 hub/offload.py --member labowner                # send, verify, delete
    python3 hub/offload.py --label workspaces/labowner --restore experiments/flask_cycles/live01

On its own, for everyone (operator, firstbench, 2026-12-01: "send the heavy files too, pictures, video, automatically.
All of them, everyone's, to my cluster"): the supervisor runs `--all --interval-s 3600`. Each pass goes through every member's
workspace — the operator's and each account's — and the hub's own picture records (state/calibration_runs and the
like), to the operator's archive on cluster. A member's file stays AUTO_RECENT_H after it was last written, or
LOW_DISK_RECENT_H while the disk is under disk.WARN_GB. A file the archive holds but this account may not delete
(a member's directory not yet opened to the operator's group: hub/members.share_own does that at their next login)
is remembered in state/offload/<label>.undeleted.json and is not sent again. state/offload/status.json is the last
pass.
Members read their own records in the operator's archive, from their own account on the archive machine
(operator, 2026-12-01: a second copy in each member's home is not needed if they can read this one): what is sent is
made readable there, and archive_note() is what their login prints — where their workspace, sessions and heavy files
are.
Files git tracks in a workspace are never offloaded (tracked()): they are the member's code.
Not only pictures (operator, 2026-12-06: "send whatever may be sent"): the hub's motion records (state/motion, every
file, after a week here or a day while the disk is low) and a workspace's history set aside by hub.workspace.detach()
go the same way, and so do the arm servers' logs, cut into dated files (rotate_arm_server_logs).

    python3 hub/offload.py --all --dry-run                # every target: files and GB that would go
    python3 hub/offload.py --all                          # one pass
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import registry  # noqa: E402

# where this lab keeps what leaves the bench: site/registry/site.json "archive" (None: this lab has no archive,
# and nothing is sent or deleted)
DESTINATION = registry.site_value("archive", "offload")
NO_ARCHIVE = 'no archive is set for this lab: site/registry/site.json "archive" (docs/DEPLOY.md, "What belongs to a lab")'
MANIFESTS = ROOT / "state" / "offload"
BATCH_BYTES = 400e6
RECENT_S = 3600.0              # a file touched in the last hour may still be in use
AUTO_RECENT_H = 6.0            # --all: a member's file stays here this long after it was last written ...
LOW_DISK_RECENT_H = 1.0        # ... or this long while the disk is under disk.WARN_GB
STATE_RECORDS = {"calibration_runs": 168.0, "recordings": 24.0, "clips": 168.0, "videos": 168.0, "arm_identify": 168.0,
                 "home_check": 168.0,      # the hub's own picture records: state/<folder> -> hours kept here
                 "analysis": 72.0}         # the agents' analysis pictures (2 GB by 2026-12-02, never moved before)
# Below LOW_DISK_GB the bench keeps less: members' files LOW_DISK_RECENT_H, the hub's records LOW_DISK_STATE_H. It
# used to wait for disk.WARN_GB (5 GB), the very floor at which the recorder stops: on 2026-12-02 it stopped
# 18:25-19:23 and a task's video lost the cap coming off. Moving starts well before that now.
LOW_DISK_GB = 15.0
LOW_DISK_STATE_H = 6.0
# The hub's own text records that grow without end and are read only while recent: every file in the folder goes,
# not only pictures. state/motion is one file per move (hub/routes, hub/videos and hub/review read the last hours or
# days of it; admin/site/fit_torque_model.py fits from whatever is here) and reached 2.5 GB in two months with
# nothing ever moving it, while the disk sat at 99% and the recorder stopped (operator, firstbench, 2026-12-06: "why
# are you keeping those? send whatever may be sent"). folder -> hours kept here, and while the disk is low.
# Kinds that are worth having for a few hours and worth keeping nowhere. The bench microphone writes about
# 0.8 GB of FLAC a day, and the fair test of 2026-12-12 found that a grip on an object and a grip on nothing
# sound the same, so there is nothing in the bulk to mine (operator, 2026-12-15: the sound is for laying over
# what happened and learning from it, not for keeping all of). The microphone keeps running, so the minutes
# around something worth explaining are still there to listen to on the day; after this many hours they are
# deleted here and sent nowhere. folder under state/ -> (patterns, hours).
STATE_DROPS = {"recordings": (("*.flac", "*.wav", "*.m4a", "*.opus"), 12.0)}

STATE_TEXT_RECORDS = {"motion": (168.0, 24.0), "arm_server_logs": (72.0, 24.0)}
# Each arm server's log (state/coned_<arm>_server.log, hub/coned.py) grows about 35 MB a day, most of it the CAN
# loop's "running too slow" warnings. The shipper copied the whole of each into state/outbox every 15 minutes it had
# grown, and past its 200 MB a log was never sent again at all (a file that never stops growing never settles). Past
# ROTATE_BYTES a log's content moves to state/arm_server_logs/<name>-<time>.log, which is sent once and then goes
# to the archive like the motion records.
ARM_SERVER_LOGS = "coned_*_server.log"
ROTATE_BYTES = 32e6
# hub.workspace.detach() sets a workspace's old .git aside next to it as "<name>.git-from-kit-<date>": history that
# nothing reads (3.8 GB for one workspace on firstbench). The whole directory goes; --restore brings it back.
SET_ASIDE_HISTORY = ".git-from-kit-"
HISTORY_KEPT_H = 24.0


def _env() -> dict:
    from hub.shipper import ssh_env
    return ssh_env()


def _ssh(host: str, command: str, data: bytes | None = None, timeout: float = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(["ssh", "-o", "BatchMode=yes", host, command], input=data,
                          capture_output=True, timeout=timeout, env=_env())


def _remote(path: str) -> str:
    return "~/" + shlex.quote(path[2:]) if path.startswith("~/") else shlex.quote(path)


def heavy_files(root: Path, recent_s: float | None = None, patterns: list[str] | None = None,
                min_bytes: int = 0) -> list[Path]:
    """The files that go: those matching workspace.HEAVY (pictures, arrays, video, weights, archives), or the
    given patterns instead (a one-off, e.g. ["*.html", "*.json"] with min_bytes for an experiment's big viewer
    pages and result dumps), older than recent_s."""
    from hub.workspace import HEAVY
    HEAVY = patterns or HEAVY
    now = time.time()
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in (".git", "__pycache__")]
        for name in filenames:
            if any(fnmatch.fnmatch(name.lower(), p) for p in HEAVY):
                path = Path(dirpath) / name
                try:
                    st = path.lstat()
                except OSError:
                    continue
                if path.is_symlink() or now - st.st_mtime < (RECENT_S if recent_s is None else recent_s):
                    continue
                if st.st_size < min_bytes:
                    continue
                out.append(path)
    return sorted(out)


def tracked(base: Path) -> set[str]:
    """What git tracks under base, relative to it. A tracked picture or archive is part of the member's
    code — a demo's media, a task's reference data — and is never offloaded: deleting it here would show
    as a deletion in their repository, and the next automatic save would commit it. What a run writes is
    untracked, and that is what goes."""
    try:
        r = subprocess.run(["git", "-c", f"safe.directory={base}", "ls-files", "-z"], cwd=str(base),
                           capture_output=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {name for name in r.stdout.decode(errors="replace").split("\0") if name} if r.returncode == 0 else set()


def _md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def unposted_video(base: Path, rel: str) -> bool:
    """True when this file belongs to a video nobody has been shown yet, which is not a record to file away.

    hub/videos.py archives a video itself the moment it is posted (older_than_h=0), so nothing that has gone
    out is waiting here anyway. On 2026-12-14 the four success videos of 00:28-00:50 were sent to cluster and
    deleted here at 06:56 - six hours after they were made, while the disk was low, and before anyone had
    seen them - and the posting command answered "the video file is not on the bench (archived?)" four
    times. A video that was never posted is work that has not been delivered."""
    head = rel.split("/", 1)[0]
    manifest = base / head / "manifest.json"
    if not manifest.is_file():
        return False
    try:
        return ((json.loads(manifest.read_text()).get("slack") or {}).get("posted") is not True)
    except (OSError, ValueError):
        return False


def offload(base: Path, label: str, dry_run: bool = False, destination: str = DESTINATION,
            older_than_h: float | None = None, patterns: list[str] | None = None, min_bytes: int = 0,
            include_tracked: bool = False, stays=None) -> dict:
    """Send, verify and delete the heavy files under base; report what happened. min_bytes and include_tracked
    are for a deliberate one-off by the person who owns the files (see heavy_files); the automatic pass uses
    patterns only for the hub's own text records and set-aside history (targets())."""
    if not destination:                                  # nowhere verified to keep a copy: nothing is deleted
        return {"base": str(base), "sent": 0, "deleted": 0, "skipped": NO_ARCHIVE}
    host, _, remote_root = destination.partition(":")
    remote_dir = f"{remote_root.rstrip('/')}/{label}"
    in_git = set() if include_tracked else tracked(base)
    found = [p for p in heavy_files(base, None if older_than_h is None else older_than_h * 3600, patterns, min_bytes)
             if str(p.relative_to(base)) not in in_git]
    if stays is not None:                               # files this target is not finished with yet
        found = [p for p in found if not stays(base, str(p.relative_to(base)))]
    # A file its owner's session has not opened to the lab yet (0600 until their session ends) would fail the
    # whole batch in tar: it waits for a later pass.
    files = [p for p in found if os.access(p, os.R_OK)]
    total = sum(p.stat().st_size for p in files)
    if dry_run:
        return {"base": str(base), "files": len(files), "gb": round(total / 1e9, 2), "to": f"{host}:{remote_dir}",
                "unreadable": len(found) - len(files)}
    MANIFESTS.mkdir(parents=True, exist_ok=True)
    manifest = MANIFESTS / f"{label.replace('/', '_')}.jsonl"
    done = {"sent": 0, "deleted": 0, "freed_gb": 0.0, "kept": [], "errors": [], "unreadable": len(found) - len(files)}
    # Files the archive already holds (checksum matched) that could not be deleted here: try the delete
    # again, and do not send them a second time.
    undeleted_path = MANIFESTS / f"{label.replace('/', '_')}.undeleted.json"
    try:
        undeleted = json.loads(undeleted_path.read_text())
    except (OSError, ValueError):
        undeleted = {}
    still, to_send = {}, []
    with manifest.open("a") as log:
        for path in files:
            name = str(path.relative_to(base))
            rec, st = undeleted.get(name), path.stat()
            if not rec or rec["bytes"] != st.st_size or rec["mtime_ns"] != st.st_mtime_ns:
                to_send.append(path)                    # new, or changed since it was archived
                continue
            try:
                path.unlink()
            except OSError:
                still[name] = rec
                continue
            log.write(json.dumps({"path": name, "bytes": rec["bytes"], "md5": rec["md5"],
                                  "remote": f"{host}:{remote_dir}/{name}", "unix_s": round(time.time())}) + "\n")
            done["deleted"] += 1
            done["freed_gb"] += rec["bytes"] / 1e9
    undeleted, files = still, to_send
    batch, size = [], 0
    for path in files + [None]:
        if path is not None:
            batch.append(path)
            size += path.stat().st_size
            if size < BATCH_BYTES:
                continue
        if not batch:
            break
        names = [str(p.relative_to(base)) for p in batch]
        tar = subprocess.Popen(["tar", "-C", str(base), "--null", "-T", "-", "-cf", "-"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE)
        ssh = subprocess.Popen(["ssh", "-o", "BatchMode=yes", "-o", "ServerAliveInterval=30", host,
                                f"umask 022 && mkdir -p {_remote(remote_dir)} && tar -C {_remote(remote_dir)} -xf -"],
                               stdin=tar.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_env())
        tar.stdout.close()            # ssh is the pipe's only reader now: tar sees EOF when ssh goes
        try:
            tar.stdin.write("\0".join(names).encode())
            tar.stdin.close()
            _, err = ssh.communicate(timeout=7200)
            tar.wait(timeout=600)
        except (subprocess.TimeoutExpired, BrokenPipeError) as exc:
            for proc in (ssh, tar):
                proc.kill()
            ssh.wait(); tar.wait()
            err = str(exc).encode()
        if ssh.returncode != 0 or tar.returncode != 0:
            text = f"send failed (ssh {ssh.returncode}, tar {tar.returncode}): {err.decode(errors='replace')[-300:]}"
            done["errors"].append(text)
            print(json.dumps({"error": text, "files": len(batch)}), flush=True)
            batch, size = [], 0
            continue
        done["sent"] += len(batch)
        # readable by every account on the archive machine (as the shipper's files are): members read their
        # own records there. Then the checksums.
        digests = _ssh(host, f"cd {_remote(remote_dir)} && xargs -0 sh -c 'chmod a+r -- \"$@\" && md5sum -- \"$@\"' sh",
                       "\0".join(names).encode()).stdout.decode()
        remote = {}
        for line in digests.splitlines():
            digest, _, name = line.partition("  ")
            remote[name] = digest
        with manifest.open("a") as log:
            for path, name in zip(batch, names):
                n = path.stat().st_size
                local = _md5(path)
                if remote.get(name) != local:
                    done["kept"].append(name)
                    continue
                try:
                    st = path.stat()
                    path.unlink()
                except OSError as exc:              # another member's file: archived, but it stays here
                    done["kept"].append(f"{name} ({exc.strerror})")
                    undeleted[name] = {"bytes": n, "mtime_ns": st.st_mtime_ns, "md5": local}
                    continue
                log.write(json.dumps({"path": name, "bytes": n, "md5": local, "remote": f"{host}:{remote_dir}/{name}",
                                      "unix_s": round(time.time())}) + "\n")
                done["deleted"] += 1
                done["freed_gb"] += n / 1e9
        print(json.dumps({"batch": len(batch), "deleted_so_far": done["deleted"],
                          "freed_gb": round(done["freed_gb"], 2)}), flush=True)
        batch, size = [], 0
    done["freed_gb"] = round(done["freed_gb"], 2)
    done["archived_but_not_deletable_here"] = len(undeleted)
    done["kept"] = done["kept"][:50]
    done["manifest"] = str(manifest)
    tmp = undeleted_path.with_name(undeleted_path.name + ".tmp")
    tmp.write_text(json.dumps(undeleted))
    os.replace(tmp, undeleted_path)
    return done


def archive_note(member: str) -> str:
    """What a member's login prints: where their records are in the lab's archive, readable from their own
    account on the archive machine (site/registry/site.json "archive_for_members": {"name", "path"}). Empty on a
    bench that says nothing about it."""
    try:
        cfg = json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("archive_for_members")
    except (OSError, ValueError):
        cfg = None
    if not cfg or not cfg.get("path"):
        return ""
    root = cfg["path"].rstrip("/")
    return (f"  ARCHIVE  everything of yours is kept on {cfg.get('name', 'the archive machine')}; read it there from your own account:\n"
            f"             {root}/workspace-{member}/             your workspace (code, JSON, text, pictures)\n"
            f"             {root}/offload/workspaces/{member}/    pictures, arrays and video — moved off this machine\n"
            f"                                                    a few hours after they are written\n"
            f"             {root}/codex-sessions-{member}/        your agent sessions")


def targets() -> list[tuple[Path, str, float | None, list[str] | None]]:
    """Everything --all goes through: (directory, label under the archive's offload/, hours a file is kept
    here - None for the members' rule, file patterns - None for the heavy ones). Every member's workspace and
    the history set aside next to it, then the hub's own picture records and its growing text records."""
    from hub import members, workspace
    names = set(members.members())
    if workspace.WORKSPACES.is_dir():
        names |= {p.name for p in workspace.WORKSPACES.iterdir() if p.is_dir()}
    out = []
    for member in sorted(names):
        try:
            base = Path(workspace.workspace_dir(member))
        except ValueError:
            continue
        if base.is_dir():
            out.append((base, f"workspaces/{member}", None, None))
        if base.parent.is_dir():
            for history in sorted(base.parent.glob(f"{base.name}{SET_ASIDE_HISTORY}*")):
                if history.is_dir() and not history.is_symlink():
                    out.append((history, f"workspace-history/{member}/{history.name}", HISTORY_KEPT_H, ["*"]))
    for folder, hours in STATE_RECORDS.items():
        if (ROOT / "state" / folder).is_dir():
            out.append((ROOT / "state" / folder, f"hub-state/{folder}", hours, None))
    for folder in STATE_TEXT_RECORDS:
        if (ROOT / "state" / folder).is_dir():
            out.append((ROOT / "state" / folder, f"hub-state/{folder}", STATE_TEXT_RECORDS[folder][0], ["*"]))
    return out


def rotate_arm_server_logs(dry_run: bool = False) -> list[str]:
    """Move the content of each arm server log past ROTATE_BYTES into state/arm_server_logs/, and start the log
    again: copy, then truncate in place. The server keeps the file open for appending (O_APPEND), so it goes on
    writing at the new end; only what it writes between the copy and the truncation, a millisecond, is lost."""
    state = ROOT / "state"
    out = []
    for log in sorted(state.glob(ARM_SERVER_LOGS)):
        try:
            if log.is_symlink() or log.stat().st_size < ROTATE_BYTES:
                continue
        except OSError:
            continue
        dest = state / "arm_server_logs" / f"{log.stem}-{time.strftime('%Y%m%d-%H%M%S')}.log"
        out.append(str(dest.relative_to(ROOT)))
        if dry_run:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with log.open("rb") as src, dest.open("wb") as dst:
            shutil.copyfileobj(src, dst, 1 << 20)
            os.truncate(log, 0)
    return out


def drop_old(base: Path, patterns, hours: float, dry_run: bool = False) -> dict:
    """Delete files of these kinds older than `hours` under base, archiving nothing.

    The counterpart of offload() for things that are not worth a copy anywhere: there is no checksum to
    compare because no copy is made. Only the named patterns are touched, and only inside `base`."""
    found = heavy_files(base, float(hours) * 3600, [p.lower() for p in patterns], 0)
    total = sum(p.stat().st_size for p in found if p.exists())
    if dry_run:
        return {"would_drop": len(found), "gb": round(total / 1e9, 3)}
    gone, errors = 0, []
    for path in found:
        try:
            path.unlink()
            gone += 1
        except OSError as exc:
            errors.append(f"{path.name}: {exc}"[:120])
    return {"dropped": gone, "freed_gb": round(total / 1e9, 3), "errors": errors[:3]}


def offload_all(dry_run: bool = False, destination: str = DESTINATION) -> dict:
    """One pass over targets(); what happened is returned and, for a real pass, kept as status.json."""
    from hub import disk
    free = disk.free_gb()
    low = free < LOW_DISK_GB
    recent_h = LOW_DISK_RECENT_H if low else AUTO_RECENT_H
    out = {"unix_s": round(time.time()), "free_gb_before": round(free, 1), "members_files_kept_h": recent_h,
           "targets": {}}
    try:
        out["rotated_logs"] = rotate_arm_server_logs(dry_run)
    except OSError as exc:
        out["rotated_logs"] = [f"failed: {exc}"[:200]]
    for base, label, hours, patterns in targets():
        try:
            low_h = STATE_TEXT_RECORDS.get(label.removeprefix("hub-state/"), (None, LOW_DISK_STATE_H))[1]
            keep_h = recent_h if hours is None else (min(hours, low_h) if low else hours)
            stays = unposted_video if label == "hub-state/videos" else None
            r = offload(base, label, dry_run, destination, keep_h, patterns, stays=stays)
        except Exception as exc:                        # noqa: BLE001 - one target must not stop the others
            r = {"errors": [f"{type(exc).__name__}: {exc}"[:300]]}
        r.pop("manifest", None)
        r["kept"] = len(r["kept"]) if isinstance(r.get("kept"), list) else r.get("kept", 0)
        out["targets"][label] = r
    out["dropped"] = {}
    for folder, (patterns, hours) in STATE_DROPS.items():
        base = ROOT / "state" / folder
        if not base.is_dir():
            continue
        try:
            out["dropped"][folder] = drop_old(base, patterns, hours, dry_run)
        except Exception as exc:                        # noqa: BLE001 - one folder must not stop the pass
            out["dropped"][folder] = {"errors": [f"{type(exc).__name__}: {exc}"[:200]]}
    out["free_gb_after"] = round(disk.free_gb(), 1)
    out["freed_gb"] = round(sum(t.get("freed_gb", 0) for t in out["targets"].values()), 2)
    out["errors"] = sum(len(t.get("errors", [])) for t in out["targets"].values())
    if not dry_run:
        MANIFESTS.mkdir(parents=True, exist_ok=True)
        tmp = MANIFESTS / "status.json.tmp"
        tmp.write_text(json.dumps(out, indent=1))
        os.replace(tmp, MANIFESTS / "status.json")
    return out


def restore(label: str, prefix: str, base: Path, destination: str = DESTINATION, only: list | None = None) -> dict:
    """Bring offloaded files whose path starts with prefix back into base; with `only`, just the paths named in it
    (one connection for files that share no prefix: one camera's recordings of a day, 2026-12-08)."""
    if not destination:
        return {"restored": 0, "error": NO_ARCHIVE}
    host, _, remote_root = destination.partition(":")
    remote_dir = f"{remote_root.rstrip('/')}/{label}"
    manifest = MANIFESTS / f"{label.replace('/', '_')}.jsonl"
    names = sorted({json.loads(l)["path"] for l in manifest.read_text().splitlines()
                    if json.loads(l)["path"].startswith(prefix)})
    if only is not None:
        names = [n for n in names if n in set(only)]
    if not names:
        return {"restored": 0, "note": f"nothing offloaded under {prefix}"}
    tar = subprocess.run(["ssh", "-o", "BatchMode=yes", host,
                          f"cd {_remote(remote_dir)} && tar --null -T - -cf -"],
                         input="\0".join(names).encode(), capture_output=True, timeout=7200, env=_env())
    if tar.returncode != 0:
        return {"restored": 0, "error": tar.stderr.decode()[-200:]}
    subprocess.run(["tar", "-C", str(base), "-xf", "-"], input=tar.stdout, check=True)
    return {"restored": len(names), "into": str(base)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--member", help="offload this member's workspace (workspaces/<member>/work)")
    p.add_argument("--base", type=Path, help="or any directory")
    p.add_argument("--label", help="where it goes under the archive's offload/ (default workspaces/<member>)")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--restore", metavar="PREFIX")
    p.add_argument("--destination", default=DESTINATION)
    p.add_argument("--older-than-h", type=float, help="only files last written longer ago than this "
                   "(keeps what a running session may still look at)")
    p.add_argument("--patterns", help="comma-separated file patterns instead of the heavy ones, e.g. '*.html,*.json'")
    p.add_argument("--min-mb", type=float, default=0.0, help="only files at least this large")
    p.add_argument("--include-tracked", action="store_true",
                   help="also files git tracks (your own workspace, a deliberate one-off; commit the deletions after)")
    p.add_argument("--all", action="store_true", help="every member's workspace and the hub's picture records")
    p.add_argument("--interval-s", type=float, help="with --all: repeat for ever, this long between passes")
    a = p.parse_args()
    if a.all:
        while True:
            out = offload_all(a.dry_run, a.destination)
            print(json.dumps(out if a.interval_s is None else
                             {k: out[k] for k in ("unix_s", "free_gb_before", "free_gb_after", "freed_gb", "errors")},
                             indent=None if a.interval_s else 2), flush=True)
            if a.interval_s is None:
                return 0
            time.sleep(a.interval_s)
    if a.member:
        from hub import workspace
        base = Path(workspace.workspace_dir(a.member))
        label = a.label or f"workspaces/{a.member}"
    else:
        base, label = a.base, a.label
    if a.restore is not None:
        print(json.dumps(restore(label, a.restore, base, a.destination), indent=2))
    else:
        print(json.dumps(offload(base, label, a.dry_run, a.destination, a.older_than_h,
                                 a.patterns.split(",") if a.patterns else None, int(a.min_mb * 1e6),
                                 a.include_tracked), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
