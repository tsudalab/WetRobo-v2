"""Getting a lab member onto the GPU cluster, the first time they need one.

Robot control runs on this machine; the cluster is for the parts that need a GPU —
segmentation, a diffusion policy, a model that will not fit here. The first time
someone's agent reaches that point, this module is what it should call. It walks
the member through the one path that works, and refuses to paper over the step
only a human can do.

The path:

1. `setup(member)` makes that member their own key pair and SSH config, under
   their own workspace. Nobody borrows anybody else's account — the cluster bills
   and audits per person, and the lab's archive lives in one member's home.
2. The member sends the printed request to the cluster administrator. This is the
   step that needs a human; the hub cannot create accounts.
3. `check(member)` says, in plain terms, which steps are done and what is left.
4. `status()` and `submit(...)` work once the account exists. Jobs always go
   through Slurm: a login shell sees no GPUs at all, which is the single most
   common way a first attempt fails.

    python3 hub/gpu.py setup --member member_k --cluster-user member_k
    python3 hub/gpu.py check --member member_k
    python3 hub/gpu.py submit --member member_k --gpus 1 --hours 2 -- python train.py
"""
from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

WORKSPACES = ROOT / "workspaces"
from hub import registry  # noqa: E402

# the lab's GPU cluster: site/registry/site.json "gpu" (a lab without the key has none; setup() says so)
_GPU = registry.site().get("gpu") or {}
JUMP_HOST = _GPU.get("jump_host")
DEFAULT_NODE = _GPU.get("default_node")
ADMIN_HINT = _GPU.get("admin") or "the cluster's administrator"
NO_CLUSTER = 'no GPU cluster is set for this lab: site/registry/site.json "gpu" (jump_host, default_node, admin)'


def member_dir(member: str) -> Path:
    """Where a member's cluster key lives: their own home if they have an account.

    Under the hub's workspaces/ the member's own processes cannot write at all once
    they have an account, and the key would sit in a tree the operator owns.
    """
    if not member.replace("_", "").replace("-", "").isalnum():
        raise ValueError(f"member names are plain words; {member!r} is not one")
    from hub import workspace
    home = workspace.own_account(member)
    return home / ".wetrobo" / "gpu" if home else WORKSPACES / member / ".gpu"


def config_path(member: str) -> Path:
    return member_dir(member) / "ssh_config"


def key_path(member: str) -> Path:
    return member_dir(member) / f"id_ed25519_{_GPU.get('key_name') or 'cluster'}"


def settings_path(member: str) -> Path:
    return member_dir(member) / "settings.json"


def settings(member: str) -> dict:
    path = settings_path(member)
    return json.loads(path.read_text()) if path.is_file() else {}


def setup(member: str, cluster_user: str, node: str = DEFAULT_NODE) -> dict:
    """Create this member's own key and SSH config, and print what to send the admin."""
    if not JUMP_HOST or not node:
        return {"member": member, "ready": False, "error": NO_CLUSTER}
    directory = member_dir(member)
    directory.mkdir(parents=True, exist_ok=True)
    os.chmod(directory, 0o700)

    key = key_path(member)
    created = False
    if not key.is_file():
        subprocess.run(["ssh-keygen", "-t", "ed25519", "-N", "", "-C",
                        f"wetrobo-{member}@{registry.site().get('name') or 'hub'}", "-f", str(key)],
                       check=True, capture_output=True)
        created = True
    os.chmod(key, 0o600)
    public = key.with_suffix(".pub").read_text().strip()

    config_path(member).write_text(f"""# WetRobo GPU access for {member}. Used with: ssh -F {config_path(member)} {node}
Host {JUMP_HOST}
    HostName {JUMP_HOST}
    User {cluster_user}
    IdentityFile {key}
    IdentitiesOnly yes

Host cluster0*
    HostName %h
    User {cluster_user}
    IdentityFile {key}
    IdentitiesOnly yes
    ProxyJump {cluster_user}@{JUMP_HOST}
    ServerAliveInterval 60
""")
    settings_path(member).write_text(json.dumps(
        {"member": member, "cluster_user": cluster_user, "node": node,
         "jump_host": JUMP_HOST}, indent=2) + "\n")

    # From here the member does nothing but send the request: the watcher takes
    # over, and finishes the setup the moment the account answers.
    from hub import gpuonboard
    gpuonboard.mark_pending(member, cluster_user)

    request = (
        f"Subject: cluster account for {member} (WetRobo)\n\n"
        f"Could you create an account on {JUMP_HOST} for {member} (requested login: "
        f"{cluster_user}) and add this public key to ~/.ssh/authorized_keys?\n\n"
        f"{public}\n\n"
        f"They will use GPUs through Slurm from the WetRobo robot machine.")
    return {"member": member, "cluster_user": cluster_user, "key_created": created,
            "public_key": public, "ssh_config": str(config_path(member)),
            "next_step": f"send this to {ADMIN_HINT} — nothing else is needed from you",
            "then": "the hub checks every few minutes, and when the account answers it "
                    "makes your scratch directory, runs a real GPU job to prove it works, "
                    "and posts the result to the lab board",
            "request": request}


def _ssh(member: str, command: str, timeout_s: float = 45.0) -> subprocess.CompletedProcess:
    conf = settings(member)
    node = conf.get("node", DEFAULT_NODE)
    return subprocess.run(
        ["ssh", "-F", str(config_path(member)), "-o", "BatchMode=yes",
         "-o", "ConnectTimeout=20", node, command],
        capture_output=True, text=True, timeout=timeout_s, check=False)


def check(member: str) -> dict:
    """Which steps are done, and the one thing to do next."""
    if not JUMP_HOST:
        return {"member": member, "ready": False, "error": NO_CLUSTER}
    if not settings_path(member).is_file():
        return {"member": member, "ready": False,
                "next_step": f"run setup: python3 hub/gpu.py setup --member {member} "
                             f"--cluster-user <their cluster login>"}
    conf = settings(member)
    try:
        probe = _ssh(member, "id -un; sinfo -h -o '%N %G' | head -3")
    except subprocess.TimeoutExpired:
        return {"member": member, "ready": False, "cluster_user": conf["cluster_user"],
                "next_step": "the cluster did not answer in time; try again, and check "
                             "you are on a network that can reach " + JUMP_HOST}
    if probe.returncode == 0:
        return {"member": member, "ready": True, "cluster_user": conf["cluster_user"],
                "login": probe.stdout.splitlines()[0] if probe.stdout else "",
                "note": "account works; submit with gpu.submit, never by running on a "
                        "login shell — a login shell sees no GPUs"}
    reason = (probe.stderr or "").strip().splitlines()
    return {"member": member, "ready": False, "cluster_user": conf["cluster_user"],
            "error": reason[-1] if reason else f"ssh exited {probe.returncode}",
            "next_step": f"the key is made but the account is not usable yet — send the "
                         f"request from setup to {ADMIN_HINT}, then run check again",
            "public_key": key_path(member).with_suffix(".pub").read_text().strip()}


def status(member: str) -> dict:
    """What the cluster has free right now, read with this member's own account."""
    probe = _ssh(member, "sinfo -N -h -o '%N|%t|%G'; echo ---; squeue -h -o '%u|%T|%b|%N'")
    if probe.returncode != 0:
        return {"ready": False, **check(member)}
    nodes, jobs, seen_divider = [], [], False
    for line in probe.stdout.splitlines():
        if line.strip() == "---":
            seen_divider = True
            continue
        parts = line.split("|")
        if not seen_divider and len(parts) >= 3:
            nodes.append({"node": parts[0].strip(), "state": parts[1].strip(),
                          "gres": parts[2].strip()})
        elif seen_divider and len(parts) >= 4:
            jobs.append({"user": parts[0], "state": parts[1], "gpus": parts[2],
                         "node": parts[3]})
    return {"ready": True, "nodes": nodes, "running": [j for j in jobs if j["state"] == "RUNNING"],
            "pending": [j for j in jobs if j["state"] == "PENDING"]}


def submit(member: str, command: str, gpus: int = 1, hours: float = 2.0,
           gpu_type: str = "", job_name: str = "wetrobo", cpus: int = 4,
           memory_gb: int = 32) -> dict:
    """Queue a GPU job as this member. Slurm decides when it runs."""
    state = check(member)
    if not state.get("ready"):
        return {"submitted": False, **state}
    gres = f"gpu:{gpu_type}:{gpus}" if gpu_type else f"gpu:{gpus}"
    minutes = max(5, int(hours * 60))
    sbatch = (f"sbatch --job-name={shlex.quote(job_name)} --gres={gres} "
              f"--cpus-per-task={cpus} --mem={memory_gb}G --time={minutes} "
              f"--output=slurm-%j.out --wrap={shlex.quote(command)}")
    probe = _ssh(member, sbatch, timeout_s=90.0)
    if probe.returncode != 0:
        return {"submitted": False, "error": (probe.stderr or probe.stdout).strip()[:400],
                "sbatch": sbatch}
    job_id = "".join(ch for ch in probe.stdout if ch.isdigit())
    return {"submitted": True, "job_id": job_id, "gres": gres, "minutes": minutes,
            "output": f"slurm-{job_id}.out in the member's cluster home",
            "note": "check it with gpu.jobs; the job runs when Slurm schedules it"}


def jobs(member: str) -> dict:
    probe = _ssh(member, "squeue -h -u $USER -o '%i|%j|%T|%M|%b|%R'")
    if probe.returncode != 0:
        return {"ready": False, **check(member)}
    out = []
    for line in probe.stdout.splitlines():
        parts = line.split("|")
        if len(parts) >= 6:
            out.append({"job_id": parts[0], "name": parts[1], "state": parts[2],
                        "elapsed": parts[3], "gpus": parts[4], "where": parts[5]})
    return {"ready": True, "jobs": out}


def cancel(member: str, job_id: str) -> dict:
    if not job_id.isdigit():
        raise ValueError("job ids are numeric")
    probe = _ssh(member, f"scancel {job_id}")
    return {"cancelled": probe.returncode == 0,
            "error": (probe.stderr or "").strip()[:200] or None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)

    one = sub.add_parser("setup")
    one.add_argument("--member", required=True)
    one.add_argument("--cluster-user", required=True)
    one.add_argument("--node", default=DEFAULT_NODE)

    for name in ("check", "status", "jobs"):
        probe = sub.add_parser(name)
        probe.add_argument("--member", required=True)

    run = sub.add_parser("submit")
    run.add_argument("--member", required=True)
    run.add_argument("--gpus", type=int, default=1)
    run.add_argument("--gpu-type", default="")
    run.add_argument("--hours", type=float, default=2.0)
    run.add_argument("--name", default="wetrobo")
    run.add_argument("command", nargs=argparse.REMAINDER)

    stop = sub.add_parser("cancel")
    stop.add_argument("--member", required=True)
    stop.add_argument("--job-id", required=True)

    args = parser.parse_args()
    if args.action == "setup":
        result = setup(args.member, args.cluster_user, args.node)
        print(result.pop("request"))
        print()
    elif args.action == "submit":
        command = " ".join(args.command[1:] if args.command[:1] == ["--"] else args.command)
        if not command:
            parser.error("give the command to run after --")
        result = submit(args.member, command, args.gpus, args.hours, args.gpu_type, args.name)
    elif args.action == "cancel":
        result = cancel(args.member, args.job_id)
    else:
        result = {"check": check, "status": status, "jobs": jobs}[args.action](args.member)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
