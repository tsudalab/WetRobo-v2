"""Finishes GPU onboarding by itself, the moment the administrator provisions it.

Sending the request should be the last thing a member has to do. From then on this
watcher checks their access every few minutes, and the first time it works it does
the rest without anyone being asked: makes their scratch directory on the cluster,
runs a real GPU job to prove the thing works, records which card answered, and
posts it to the lab board. The member comes back to a working account rather than
a to-do item.

Two failure modes are kept apart, because they deserve opposite responses. An
account that does not exist yet looks like a refused login — the normal state while
an administrator gets to the request, and nothing to act on. Anything else (host
unreachable, a key rejected after the account exists, a smoke job that fails on the
node) is something actually being wrong, and after a grace period it is written up
as a report on the lab board with the evidence attached, for a person or an agent
to pick up.

    python3 hub/gpuonboard.py --once
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import gpu, notes  # noqa: E402

STATE = ROOT / "state"
PENDING = STATE / "gpu_pending"
REPORTS = STATE / "gpu_reports"
REPORT_AFTER_S = 72 * 3600.0
SMOKE_WAIT_S = 900.0

# A login refused this way means the account is not there yet. That is the normal
# state while an administrator gets to the request, and it is not a fault.
WAITING_SIGNS = ("connection closed", "permission denied", "no such identity",
                 "publickey", "invalid user", "unknown user")


def pending_members() -> list[dict]:
    if not PENDING.is_dir():
        return []
    out = []
    for path in sorted(PENDING.glob("*.json")):
        try:
            out.append(json.loads(path.read_text()))
        except (OSError, json.JSONDecodeError):
            continue
    return out


def mark_pending(member: str, cluster_user: str) -> Path:
    PENDING.mkdir(parents=True, exist_ok=True)
    path = PENDING / f"{member}.json"
    if not path.is_file():
        path.write_text(json.dumps(
            {"member": member, "cluster_user": cluster_user,
             "requested_s": time.time(), "reported": False}, indent=2) + "\n")
    return path


def _update(member: str, **fields) -> dict:
    path = PENDING / f"{member}.json"
    record = json.loads(path.read_text()) if path.is_file() else {"member": member}
    record.update(fields)
    path.write_text(json.dumps(record, indent=2) + "\n")
    return record


def waiting_for_admin(error: str) -> bool:
    lowered = (error or "").lower()
    return any(sign in lowered for sign in WAITING_SIGNS)


def finish(member: str) -> dict:
    """Everything after the account exists: scratch space, a real GPU job, a note."""
    conf = gpu.settings(member)
    scratch = f"~/wetrobo/{member}"
    gpu._ssh(member, f"mkdir -p {scratch}")

    submitted = gpu.submit(
        member,
        "nvidia-smi --query-gpu=name,memory.total --format=csv,noheader; "
        "python3 -c \"import torch;print('torch', torch.__version__, "
        "'cuda', torch.cuda.is_available())\" 2>/dev/null || echo 'no torch in base env'",
        gpus=1, hours=0.2, job_name=f"wetrobo-smoke-{member}")
    if not submitted.get("submitted"):
        return {"member": member, "done": False, "stage": "smoke submit", **submitted}

    job_id = submitted["job_id"]
    deadline = time.monotonic() + SMOKE_WAIT_S
    output = ""
    while time.monotonic() < deadline:
        probe = gpu._ssh(member, f"squeue -h -j {job_id} -o %T")
        if not probe.stdout.strip():
            output = gpu._ssh(member, f"cat slurm-{job_id}.out 2>/dev/null").stdout.strip()
            break
        time.sleep(20)
    else:
        return {"member": member, "done": False, "stage": "smoke job",
                "error": f"job {job_id} had not finished after {SMOKE_WAIT_S / 60:.0f} min"}

    card = next((line for line in output.splitlines() if "," in line), "")
    ready = {"member": member, "cluster_user": conf.get("cluster_user"),
             "verified_s": time.time(), "gpu_seen": card,
             "smoke_output": output[:800], "scratch": scratch, "job_id": job_id}
    (gpu.member_dir(member) / "ready.json").write_text(json.dumps(ready, indent=2) + "\n")

    if card:
        notes.post("gpu-onboarding",
                   f"[gpu ready] {member} can use the cluster — smoke job {job_id} ran on "
                   f"{card}. Submit with gpu_submit; scratch is {scratch}.")
        (PENDING / f"{member}.json").unlink(missing_ok=True)
        return {"member": member, "done": True, **ready}
    return {"member": member, "done": False, "stage": "smoke job",
            "error": "the job ran but reported no GPU", "output": output[:400]}


def write_report(member: str, record: dict, evidence: dict) -> dict:
    """Write up a stuck onboarding once, with everything needed to resolve it."""
    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / f"{member}-{int(time.time())}.json"
    path.write_text(json.dumps({
        "member": member,
        "cluster_user": record.get("cluster_user"),
        "requested": time.strftime("%Y-%m-%d %H:%M",
                                   time.localtime(record.get("requested_s", 0))),
        "hours_waited": round((time.time() - record.get("requested_s", time.time())) / 3600, 1),
        "hub_check": evidence,
        "config": str(gpu.member_dir(member)),
        "what_to_look_at": [
            "whether the account exists on the cluster at all",
            "whether the public key reached that account's authorized_keys",
            f"the ssh config at {gpu.config_path(member)} — user, host, ProxyJump",
            "key permissions (0600) and ownership",
        ]}, indent=2) + "\n")
    _update(member, reported=True, reported_s=time.time(), report=str(path))
    notes.post("gpu-onboarding",
               f"[gpu stuck] {member}'s access has not come up after "
               f"{round((time.time() - record.get('requested_s', time.time())) / 3600)} h. "
               f"Report: {path.name}")
    return {"reported": True, "report": str(path)}


def tick(report_after_s: float = REPORT_AFTER_S) -> list[dict]:
    outcomes = []
    for record in pending_members():
        member = record["member"]
        try:
            state = gpu.check(member)
        except Exception as exc:                        # noqa: BLE001 - one member never stops the others
            # firstbench, 2026-12-11: a member's ~/.wetrobo/gpu was not readable by the hub's group, the check
            # raised PermissionError, and the watcher died and was restarted every 10 s for six hours (2000
            # times). Their failure is their record's error; it is reported like any other after the grace period.
            state = {"member": member, "ready": False, "error": f"{type(exc).__name__}: {exc}"[:300]}
        if state.get("ready"):
            outcome = finish(member)
            outcomes.append(outcome)
            if not outcome.get("done"):
                _update(member, last_error=outcome.get("error", ""),
                        last_checked_s=time.time())
            continue

        error = state.get("error", "")
        waited = time.time() - record.get("requested_s", time.time())
        _update(member, last_error=error, last_checked_s=time.time())
        # Nothing is written up before the grace period, whatever the error says.
        # An account that does not exist yet refuses the login in several different
        # ways — refused, timed out, unknown user — and none of them mean trouble
        # on the first afternoon.
        if waited < report_after_s:
            outcomes.append({"member": member,
                             "waiting": "account not created yet" if waiting_for_admin(error)
                                        else f"no answer yet ({error[:60]})",
                             "hours_waited": round(waited / 3600.0, 1)})
        elif record.get("reported"):
            outcomes.append({"member": member, "waiting": "already written up",
                             "error": error})
        else:
            written = write_report(member, record, state)
            # One sandboxed look at the member's own config, confined to that
            # directory and budgeted to once per half day. It can fix a typo in an
            # SSH config; it cannot create an account, and is told so.
            from hub import integrator
            written["integrator"] = integrator.launch(member)
            outcomes.append({"member": member, **written})
    return outcomes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--poll-s", type=float, default=300.0)
    parser.add_argument("--report-after-h", type=float, default=72.0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()

    while True:
        try:
            outcomes = tick(args.report_after_h * 3600.0)
        except Exception as exc:                        # noqa: BLE001 - a bad round waits for the next one
            import traceback
            traceback.print_exc()
            outcomes = [{"error": f"{type(exc).__name__}: {exc}"[:300]}]
        print(json.dumps({"unix_s": round(time.time(), 1), "pending": len(outcomes),
                          "outcomes": outcomes})[:1500], flush=True)
        (STATE / "gpu_onboarding.json").write_text(json.dumps(
            {"unix_s": time.time(), "outcomes": outcomes}, indent=2, default=str) + "\n")
        if args.once:
            return 0
        time.sleep(args.poll_s)


if __name__ == "__main__":
    raise SystemExit(main())
