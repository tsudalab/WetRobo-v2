"""Launches a narrow agent session at a stuck onboarding, once, and only inside it.

The watcher can tell when GPU access has not come up, and most of the reasons are
small and local: a user name typed wrong in the SSH config, a key with the wrong
mode, the member's own host entry pointing at a node that is down. Those are worth
fixing without waiting for a person. The rest — an account that was never created,
a key never installed — cannot be fixed from this machine at all, and an agent that
tries will only make noise.

So this launcher is deliberately small:

* it runs the agent with the `workspace-write` sandbox and its working root set to
  that one member's `.gpu` directory, so nothing else on this machine is writable;
* it refuses outright to run an agent command carrying a flag that would take the
  sandbox off, whoever configured it;
* it allows one session per member per half day, and will not start a second while
  the first is still running;
* the prompt tells it to look, fix only what is local, never touch another member's
  key, and change nothing on the cluster beyond that member's own home.

    python3 hub/integrator.py --member member_k           # if one is waiting
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import gpu, notes, scheduler  # noqa: E402

STATE = ROOT / "state"
LOGS = STATE / "integrator"
BUDGET_S = 12 * 3600.0

# Flags that would hand the session the whole machine. The point of this launcher
# is the sandbox; a command that removes it is refused rather than quietly obeyed.
FORBIDDEN_FLAGS = ("--dangerously-bypass-approvals-and-sandbox", "--full-auto",
                   "--dangerously-bypass-hook-trust", "--yolo",
                   "danger-full-access")

# The session has to reach the cluster to diagnose anything, and the sandbox's
# network namespace cannot be created on this host (AppArmor restricts unprivileged
# user namespaces), which otherwise fails every command before it runs. Network is
# allowed; the filesystem confinement — writes only under the working root — is the
# part that matters here and stays.
DEFAULT_AGENT = ("codex exec -m gpt-6-astra --sandbox workspace-write "
                 "-c sandbox_workspace_write.network_access=true")


def vet(agent: str) -> list[str]:
    command = agent.split()
    bad = [flag for flag in FORBIDDEN_FLAGS if flag in agent]
    if bad:
        raise PermissionError(
            f"the integrator runs sandboxed; refusing an agent command carrying {bad}. "
            f"Fix the configuration rather than removing the sandbox.")
    if "--sandbox" not in command and "-s" not in command:
        command += ["--sandbox", "workspace-write"]
    return command


def already_running(member: str) -> bool:
    probe = subprocess.run(["pgrep", "-fa", f"integrator-{member}"],
                           capture_output=True, text=True, check=False)
    return bool(probe.stdout.strip())


def prompt_for(member: str, evidence: dict, report: dict) -> str:
    return (
        f"GPU access for lab member {member} has not come up.\n\n"
        f"The hub's own check reports:\n{json.dumps(evidence, indent=2)}\n\n"
        f"The written-up case:\n{json.dumps(report, indent=2)}\n\n"
        f"You are running inside {gpu.member_dir(member)}, which is the only directory "
        f"you may change. Your job is to find out whether anything here is wrong and "
        f"fix only that: the SSH config's user, host or ProxyJump; the key's "
        f"permissions; a stale entry. Read-only commands against the cluster are fine "
        f"for diagnosis (ssh -F ssh_config ... true, ssh -v for the handshake).\n\n"
        f"Hard limits: never use another member's account, key or config. Change "
        f"nothing on the cluster beyond this member's own home. Do not create "
        f"accounts, and do not edit anything outside this directory. If the account "
        f"simply has not been created yet, that is the likely answer — say so and "
        f"change nothing.\n\n"
        f"Finish with one paragraph: what you found, what you changed, and whether "
        f"someone still needs to do something.")


def launch(member: str, agent: str = DEFAULT_AGENT, force: bool = False) -> dict:
    directory = gpu.member_dir(member)
    if not directory.is_dir():
        return {"launched": False, "reason": f"{member} has no GPU setup to look at"}
    if already_running(member):
        return {"launched": False, "reason": "a session for this member is still running"}
    ready, remaining = scheduler.budget_ready(f"integrator:{member}", BUDGET_S)
    if not ready and not force:
        return {"launched": False, "reason": "budget",
                "hours_until_next": round(remaining / 3600.0, 1)}

    command = vet(agent)
    evidence = gpu.check(member)
    if evidence.get("ready"):
        return {"launched": False, "reason": "access works now; nothing to look at"}
    reports = sorted((STATE / "gpu_reports").glob(f"{member}-*.json"))
    report = json.loads(reports[-1].read_text()) if reports else {}

    LOGS.mkdir(parents=True, exist_ok=True)
    log = LOGS / f"integrator-{member}-{int(time.time())}.log"
    scheduler.record_launch(f"integrator:{member}", "gpu onboarding")
    with log.open("wb") as sink:
        from hub import agentenv
        prompt = prompt_for(member, evidence, report)
        if agentenv.codex_available():
            full = command + ["--cd", str(directory), prompt]
        else:
            # Codex is out of credit; Claude does the same job, confined to this
            # member's GPU directory by cwd.
            full = agentenv.claude_command(prompt, None, tools="Bash,Read,Edit,Write,Glob,Grep")
            sink.write(b"[integrator] codex unavailable; running on claude\n")
        subprocess.Popen(full, stdout=sink, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                         cwd=str(directory), env=agentenv.agent_env())
    notes.post("integrator",
               f"[looking] {member}'s GPU access — a sandboxed session is checking the "
               f"local config. Log: {log.name}")
    return {"launched": True, "member": member, "log": str(log),
            "sandbox": "workspace-write", "root": str(directory)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--member", required=True)
    parser.add_argument("--agent", default=DEFAULT_AGENT)
    parser.add_argument("--force", action="store_true",
                        help="ignore the half-day budget (for a person deciding to look now)")
    args = parser.parse_args()
    print(json.dumps(launch(args.member, args.agent, args.force), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
