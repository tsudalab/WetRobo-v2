"""Replays claimed tasks until the hub can say whether they actually work.

The rules this encodes are the lab's, not mine:

* a trial always starts by returning the arm to its zero pose, so a run never
  inherits wherever the last person left the arm;
* a replay runs from the task's prompt alone, in a fresh agent session with no
  human in the loop — anything else is recorded as `assisted` and does not count;
* the launcher is budgeted: one agent session per arm per half day, so the
  scheduler cannot quietly spend an afternoon of robot time;
* the end state is measured by the hub, never reported by the agent under test;
* the outcome is adoption or feedback. A task that reaches its required number of
  clean successes is certified; one that runs out of trials is returned to whoever
  claimed it, with the phase it failed in and the measurements attached.

    python3 hub/scheduler.py --once          # one decision, then exit
    python3 hub/scheduler.py                 # run under the supervisor
"""
from __future__ import annotations

import argparse
import json
import shlex
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import agentenv, leases, notes, taskqueue as queue  # noqa: E402

STATE = ROOT / "state"
FEEDBACK = STATE / "feedback"
LAUNCH_INTERVAL_S = 12 * 3600.0
HOLDER = "scheduler"


# ---- the launch budget ---------------------------------------------------
def _launch_table(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS launches(
        id INTEGER PRIMARY KEY AUTOINCREMENT, arm TEXT, task TEXT, unix_s REAL)""")


def last_launch_s(arm: str) -> float | None:
    conn = leases.connect()
    try:
        _launch_table(conn)
        row = conn.execute("SELECT MAX(unix_s) FROM launches WHERE arm=?", (arm,)).fetchone()
        return row[0] if row and row[0] else None
    finally:
        conn.close()


def record_launch(arm: str, task: str) -> None:
    conn = leases.connect()
    try:
        _launch_table(conn)
        conn.execute("INSERT INTO launches(arm,task,unix_s) VALUES(?,?,?)",
                     (arm, task, time.time()))
    finally:
        conn.close()


def budget_ready(arm: str, interval_s: float) -> tuple[bool, float]:
    last = last_launch_s(arm)
    if last is None:
        return True, 0.0
    waited = time.time() - last
    return waited >= interval_s, max(0.0, interval_s - waited)


# ---- measuring the trial, independently of what the agent says ----------
class Watcher(threading.Thread):
    """Samples the arm's published state while a trial runs.

    The agent under test is not asked whether it succeeded. This records what the
    arm did — the highest the end-effector reached, how far it ended from where it
    started, and whether a torque fault fired — and the verdict comes from that.
    """

    def __init__(self, arm: str, period_s: float = 1.0) -> None:
        super().__init__(daemon=True)
        self.arm = arm
        self.path = STATE / f"{arm}.json"
        try:
            prof = json.loads((ROOT / "site" / "arms" / f"{arm}.json").read_text())
            v = prof.get("frame", {}).get("vertical_m") or [0, 0, 1]
        except (OSError, ValueError):
            v = [0, 0, 1]
        n = sum(x * x for x in v) ** 0.5
        self.up = [x / n for x in v]           # the robot frame's true up; +z is not it on arm1
        self.period_s = period_s
        self.stop_event = threading.Event()
        self.samples: list[dict] = []
        self.torque_faults = 0

    def _holding(self) -> bool:
        """The hub's own note that this hand's last close stopped on something (hub/fallen.py note_grip). A jaw
        width alone does not say it: jaws opened part way after a miss read the same as jaws on a cap."""
        try:
            from hub import fallen
            return (fallen.HELD / f"{self.arm}.json").is_file()
        except Exception:                               # noqa: BLE001 - a sample without it is still a sample
            return False

    def run(self) -> None:
        while not self.stop_event.is_set():
            try:
                status = json.loads(self.path.read_text())
                # Field names as armd publishes them. These used to be read as
                # gripper.ratio and torque_headroom_nm, which do not exist: every
                # gripper check failed and no torque fault was ever seen.
                headroom = status.get("torque_headroom")
                self.samples.append({"unix_s": status.get("unix_s"),
                                     "ee": status.get("ee_xyz_m"),
                                     "gripper": status.get("gripper_ratio"),
                                     "headroom": headroom,
                                     "holding": self._holding()})
                if headroom is not None and float(headroom) <= 0.0:
                    self.torque_faults += 1
            except (OSError, json.JSONDecodeError):
                pass
            self.stop_event.wait(self.period_s)

    def summary(self) -> dict:
        points = [s for s in self.samples if s.get("ee")]
        if not points:
            return {"samples": 0, "note": "armd published nothing during the trial"}
        start, end = points[0]["ee"], points[-1]["ee"]
        rise = lambda ee: sum((a - b) * u for a, b, u in zip(ee, start, self.up))  # noqa: E731
        peak = max(rise(p["ee"]) for p in points)
        # Lifted while holding: the rise reached in samples where the gripper was not
        # open. Independent of how tight the close read — a flask held by its body
        # closes to 0.00, by its cap to 0.35; both lifted it on 10-13 and 10-16.
        closed = [rise(p["ee"]) for p in points if p.get("gripper") is not None and p["gripper"] < 0.85]
        gripper = [p["gripper"] for p in points if p.get("gripper") is not None]
        headrooms = [s["headroom"] for s in self.samples if s.get("headroom") is not None]
        return {
            "samples": len(points),
            "min_torque_headroom_nm": round(min(headrooms), 3) if headrooms else None,
            "start_ee_m": [round(v, 4) for v in start],
            "end_ee_m": [round(v, 4) for v in end],
            "rose_mm": round(peak * 1000, 1),
            "rose_while_closed_mm": round(max(closed) * 1000, 1) if closed else 0.0,
            "returned_mm": round(sum((a - b) ** 2 for a, b in zip(start, end)) ** 0.5 * 1000, 1),
            "gripper_min": round(min(gripper), 4) if gripper else None,
            "gripper_max": round(max(gripper), 4) if gripper else None,
            "torque_faults": self.torque_faults,
        }


def judge(success_block: dict, measured: dict) -> tuple[bool, str]:
    """Check the task's declared end state against what the arm actually did."""
    if not measured.get("samples"):
        return False, "no measurement"
    checks: list[tuple[bool, str]] = []
    if "ee_rose_at_least_mm" in success_block:
        want = float(success_block["ee_rose_at_least_mm"])
        checks.append((measured["rose_mm"] >= want,
                       f"rose {measured['rose_mm']} mm, needed {want}"))
    if "returned_within_mm" in success_block:
        want = float(success_block["returned_within_mm"])
        checks.append((measured["returned_mm"] <= want,
                       f"ended {measured['returned_mm']} mm from start, allowed {want}"))
    if success_block.get("gripper_closed_below") is not None:
        want = float(success_block["gripper_closed_below"])
        got = measured.get("gripper_min")
        checks.append((got is not None and got <= want,
                       f"gripper reached {got}, needed below {want}"))
    if success_block.get("gripper_held_above") is not None:
        want = float(success_block["gripper_held_above"])
        got = measured.get("gripper_max")
        checks.append((got is not None and got >= want,
                       f"gripper held {got}, needed above {want}"))
    if "rose_while_closed_at_least_mm" in success_block:
        want = float(success_block["rose_while_closed_at_least_mm"])
        got = measured.get("rose_while_closed_mm", 0.0)
        checks.append((got >= want, f"rose {got} mm while the gripper was closed, needed {want}"))
    if success_block.get("gripper_min_between") is not None:
        # Closed on something: tighter than open, looser than the empty-closed baseline.
        lo, hi = (float(v) for v in success_block["gripper_min_between"])
        got = measured.get("gripper_min")
        checks.append((got is not None and lo <= got <= hi,
                       f"gripper's tightest reading {got}, needed between {lo} and {hi}"))
    if success_block.get("no_torque_fault"):
        checks.append((measured["torque_faults"] == 0,
                       f"{measured['torque_faults']} torque fault sample(s)"))
    if not checks:
        return False, "the task defines no success check"
    failed = [why for ok, why in checks if not ok]
    return (not failed), "; ".join(failed) if failed else "; ".join(w for _, w in checks)


# ---- one trial -----------------------------------------------------------
REPLAYS = STATE / "replays"


def fresh_checkout(base: Path, name: str) -> Path:
    """A disposable fresh tree (the hub's shared skills) for one replay; `base` is unused.

    A replay starts clean, never in someone's working tree, and never from the kit.
    """
    REPLAYS.mkdir(parents=True, exist_ok=True)
    path = REPLAYS / f"{name}-{int(time.time())}"
    from hub import workspace
    made = workspace.fresh_tree(path)
    if made.returncode != 0:
        raise RuntimeError(f"could not make a replay checkout: {made.stderr.strip()[:200]}")
    carried = workspace.install_proven(path)
    workspace.write_agent_files(path, "the scheduler", carried)
    return path


def replay_prompt(spec: dict, arm: str) -> str:
    """The task's own words, after what a replay agent needs to know about its setup."""
    return (f"You are replaying a task to check that it reproduces. A lease on {arm} is "
            f"already held for you: your scripts pick up its token from "
            f"WETROBO_LEASE_TOKEN on their own. Do not call acquire_arm or release_arm, "
            f"and ignore any instruction below to do so. The arm has been returned to "
            f"the zero pose. Nobody will answer questions; finish the task on your own.\n\n"
            f"Task:\n{spec['prompt']}"
            + (f"\n\nWhat the previous replay of this task learned (its own notes; it did not "
               f"succeed — read them, keep what is right, and go further):\n\n{notes}"
               if (notes := previous_attempt_notes(spec.get("name", ""))) else ""))


def discard_checkout(path: Path, transcript: Path, task: str = "", base_sha: str = "") -> None:
    """Keep what the replay built beside its transcript, then remove the clone.

    A replay that fails has usually written code and a SKILL.md with what went
    wrong and what to do next time; throwing that away with the clone meant the
    next attempt started from nothing. The clone's changes are kept as a patch and
    its skill notes as a file, and the next replay of the task is handed those notes.
    """
    import shutil
    diff = subprocess.run(["git", "status", "--porcelain"], cwd=str(path),
                          capture_output=True, text=True).stdout
    if base_sha:
        committed = subprocess.run(["git", "log", "--oneline", f"{base_sha}..HEAD"], cwd=str(path),
                                   capture_output=True, text=True).stdout
        diff = (committed + diff) if committed.strip() else diff
    if diff.strip():
        transcript.with_suffix(".changes.txt").write_text(diff)
        subprocess.run(["git", "add", "-A"], cwd=str(path), check=False, capture_output=True)
        patch = subprocess.run(["git", "diff", "--cached", "--binary"] + ([base_sha] if base_sha else []),
                               cwd=str(path), capture_output=True, text=True).stdout
        if patch.strip():
            transcript.with_suffix(".patch").write_text(patch)
        notes = []
        for skill in sorted(set(path.glob("*/*/SKILL.md")) | set((path / "skills").glob("*/SKILL.md"))):
            if not task or task.replace("-", "_") in skill.parent.name.replace("-", "_"):
                notes.append(f"## {skill.parent.name}\n\n{skill.read_text()[:12000]}")
        if notes:
            transcript.with_suffix(".skill.md").write_text("\n\n".join(notes))
    shutil.rmtree(path, ignore_errors=True)


def previous_attempt_notes(task: str, limit_chars: int = 9000) -> str:
    """The skill notes the last replay of this task left behind, if any."""
    folder = STATE / "trials"
    if not folder.is_dir():
        return ""
    files = sorted(folder.glob(f"{task}-*.skill.md"), key=lambda f: f.stat().st_mtime)
    if not files:
        return ""
    text = files[-1].read_text()
    return text[:limit_chars] + ("\n…" if len(text) > limit_chars else "")
def zero_the_arm(arm: str, token: str) -> tuple[bool, str]:
    """Every trial starts here. A replay that inherits a pose proves nothing."""
    from hub.motion import Arm
    try:
        Arm(arm, token=token).go_zero()      # the scheduler's own lease
        return True, ""
    except Exception as exc:                     # noqa: BLE001 - the reason is the record
        return False, f"{type(exc).__name__}: {exc}"


def park_the_arm(arm: str, token: str) -> tuple[bool, str]:
    """Every trial ends here: folded at zero, where an idle arm waits."""
    from hub.motion import Arm
    try:
        Arm(arm, token=token).park()
        return True, ""
    except Exception as exc:                     # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


def run_trial(task: dict, agent_command: list[str], timeout_s: float,
              workspace: Path) -> dict:
    name = task["name"]
    spec = queue.definition(name)
    arm = spec.get("arm", "arm1")
    started = time.time()

    try:
        lease = leases.acquire(arm, HOLDER, purpose=f"replay {name}", ttl_s=timeout_s + 300)
    except RuntimeError as exc:
        return {"skipped": str(exc)}
    token = lease["token"]
    # The replayed agent gets the token in its environment (WETROBO_LEASE_TOKEN),
    # which armclient reads; nothing is left in a shared file for anyone else.

    zeroed, zero_error = zero_the_arm(arm, token)
    if not zeroed:
        leases.release(arm, token)
        queue.record_trial(name, arm, "clean", started, False, False,
                           failure_phase="zeroing", notes=zero_error)
        return {"task": name, "success": False, "phase": "zeroing", "detail": zero_error}

    watcher = Watcher(arm)
    watcher.start()
    transcript = STATE / "trials" / f"{name}-{int(started)}.log"
    transcript.parent.mkdir(parents=True, exist_ok=True)
    phase, detail = "agent", ""
    try:
        with transcript.open("wb") as sink:
            checkout = fresh_checkout(workspace, name)
            base_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(checkout),
                                      capture_output=True, text=True).stdout.strip()
            prompt = replay_prompt(spec, arm)
            # Replays run on Claude — Fable by default; opus or sonnet by site/registry/site.json
            # replay_model — with the hub's tools and the workspace's instructions.
            # Codex is used only if site.json says replay_agent: codex.
            model = agentenv.replay_model()
            if _replay_agent() == "codex" and agentenv.codex_available():
                codex_model = agentenv.codex_replay_model()
                command = list(agent_command)
                if "-m" in command:                      # the configured model, not the default
                    command[command.index("-m") + 1] = codex_model
                command += ["--cd", str(checkout), prompt]
                ran_on = f"codex ({codex_model})"
            else:
                command = agentenv.claude_command(prompt, checkout / "AGENTS.md", model=model)
                ran_on = f"claude ({model})"
            sink.write(f"[scheduler] replay runs on {ran_on}\n".encode())
            completed = subprocess.run(
                command, cwd=str(checkout), stdout=sink, stdin=subprocess.DEVNULL,
                stderr=subprocess.STDOUT, timeout=timeout_s, check=False,
                env=agentenv.agent_env({"WETROBO_LEASE_TOKEN": token, "WETROBO_ARM": arm}))
        detail = f"{ran_on} exited {completed.returncode}"
    except subprocess.TimeoutExpired:
        phase, detail = "timeout", f"agent did not finish within {timeout_s:.0f} s"
    finally:
        watcher.stop_event.set()
        watcher.join(timeout=5)
        measured = watcher.summary()
        if "checkout" in locals():
            discard_checkout(checkout, transcript, task=name, base_sha=base_sha)
        try:
            from hub import armclient
            armclient.stop(arm, "end of replay trial")
        except Exception:                        # noqa: BLE001 - stopping is best effort
            pass
        # However the trial ended — success, failure, timeout — the arm is left
        # parked at its zero, not wherever the agent was when the clock ran out.
        parked, park_error = park_the_arm(arm, token)
        if not parked:
            try:
                from hub import notes
                notes.post("scheduler", f"[scheduler] {arm} could not be parked at zero after the "
                                        f"{name} trial: {park_error[:160]}")
            except Exception:                    # noqa: BLE001
                pass
        leases.release(arm, token)

    # A trial the agent never got to attempt says nothing about the task. If the
    # sandbox could not start, or the agent could not authenticate, recording it as
    # a clean failure would send the member feedback for a fault that was ours —
    # and enough of them would reject a task that works.
    broken = infrastructure_fault(transcript)
    if broken:
        queue.record_trial(name, arm, "infrastructure", started, False, True,
                           failure_phase="infrastructure", evidence=json.dumps(measured),
                           notes=broken)
        notes.post(HOLDER, f"[infrastructure] replay of {name} could not run: {broken}. "
                           f"Not counted against the task.")
        return {"task": name, "arm": arm, "success": False, "phase": "infrastructure",
                "detail": broken, "counted": False, "transcript": str(transcript)}

    success, why = judge(spec.get("success", {}), measured)
    if phase == "timeout":
        success = False
    if success:
        # A clean replay that worked, with the picture of its end, in the lab's channel.
        try:
            from hub import slackpost
            frame = ROOT / "state" / "frames" / f"{spec.get('camera', 'side')}.jpg"
            slackpost.success("scheduler (unattended replay)", name, f"reproduced from the zero pose with nobody "
                              f"in the loop: {why}", [frame])
        except Exception:                    # noqa: BLE001 - Slack is a courtesy
            pass
    record = {"task": name, "arm": arm, "success": success,
              "phase": "" if success else (phase if phase != "agent" else "end state"),
              "detail": detail, "why": why, "measured": measured,
              "transcript": str(transcript)}
    if not success:
        from hub import lessons
        lessons.record("scheduler", "replay failed",
                       f"{name}: {record['phase']} — {why}", arm=arm, task=name)
    queue.record_trial(name, arm, "clean", started, success, True,
                       failure_phase=record["phase"],
                       evidence=json.dumps(measured), notes=f"{detail}; {why}")
    return record


INFRASTRUCTURE_SIGNS = {
    "bwrap:": "the agent's sandbox could not start on this host",
    "Failed RTM_NEWADDR": "the agent's sandbox could not create its network namespace",
    "setting up uid map": "the agent's sandbox is blocked by AppArmor user-namespace rules",
    "401 Unauthorized": "the agent is not signed in",
    "insufficient_quota": "the agent's account is out of credit",
    "You've hit your usage limit": "the agent's account is out of credit",
}


def infrastructure_fault(transcript: Path) -> str:
    try:
        text = transcript.read_text(errors="replace")
    except OSError:
        return ""
    for sign, meaning in INFRASTRUCTURE_SIGNS.items():
        if sign in text:
            return meaning
    return ""


# ---- verdicts ------------------------------------------------------------
def settle(task_name: str) -> dict | None:
    """Adopt the task, send it back with feedback, or leave it for more trials."""
    task = next((t for t in queue.board() if t["name"] == task_name), None)
    if not task:
        return None
    if task["clean_successes"] >= task["required_clean"]:
        verdict = (f"certified: {task['clean_successes']} clean successes in "
                   f"{task['clean_runs']} replays from the zero pose")
        queue.set_status(task_name, "certified", verdict)
        notes.post(HOLDER, f"[certified] {task_name} — {verdict}")
        # Certification is also what makes a task part of the lab's starting point:
        # the next member to open a workspace gets it without asking.
        from hub import workspace
        adopted = workspace.adopt(task_name)
        return {"task": task_name, "status": "certified", "verdict": verdict,
                "adopted": adopted}
    if task["clean_runs"] >= task["max_trials"]:
        failures = [t for t in queue.trials(task_name, "clean") if not t["success"]]
        report = {"task": task_name, "claimed_by": task["claimed_by"],
                  "claim": task["claim"], "source_session": task["source_session"],
                  "clean_runs": task["clean_runs"],
                  "clean_successes": task["clean_successes"],
                  "failures": [{"phase": f["failure_phase"], "notes": f["notes"],
                                "measured": json.loads(f["evidence"] or "{}")}
                               for f in failures]}
        FEEDBACK.mkdir(parents=True, exist_ok=True)
        path = FEEDBACK / f"{task_name}-{int(time.time())}.json"
        path.write_text(json.dumps(report, indent=2) + "\n")
        verdict = (f"not reproducible: {task['clean_successes']}/{task['clean_runs']} "
                   f"clean replays succeeded; feedback in {path.name}")
        queue.set_status(task_name, "rejected", verdict)
        notes.post(HOLDER, f"[feedback] {task_name} for {task['claimed_by']} — {verdict}")
        return {"task": task_name, "status": "rejected", "verdict": verdict,
                "feedback": str(path)}
    return None


def recover_interrupted() -> list[str]:
    """A task left `running` by a scheduler that died mid-trial is waiting again."""
    stuck = [t["name"] for t in queue.board() if t["status"] == "running"]
    for name in stuck:
        queue.set_status(name, "candidate", "returned to the queue after an interrupted trial")
    return stuck


DARK_BELOW = 60.0            # mean of the analysis frame, 0-255; lit room 110-140, lights off ~9


def bench_brightness(spec: dict) -> dict:
    """How lit the bench is, from the camera the task uses (default: the arm's first)."""
    from hub import registry, vision
    arm = {a["name"]: a for a in registry.arms()}.get(spec.get("arm", "arm1"), {})
    names = {udid: c["name"] for udid, c in registry.DEVICES["cameras"].items()}
    cameras = [spec["camera"]] if spec.get("camera") else [names[u] for u in arm.get("cameras", []) if u in names]
    for camera in cameras or ["side"]:
        try:
            frame = vision.snapshot(camera)
        except Exception:                               # noqa: BLE001 - try the next camera
            continue
        mean = float(frame.rgb.mean())
        return {"camera": camera, "mean": round(mean, 1), "dark": mean < DARK_BELOW}
    return {"camera": None, "mean": None, "dark": False,
            "note": "no camera streaming; brightness unknown, not treated as dark"}


def _replay_agent() -> str:
    try:
        return str(json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("replay_agent", "claude")).lower()
    except (OSError, ValueError):
        return "claude"


def tick(agent_command: list[str], interval_s: float, workspace: Path,
         dry_run: bool = False) -> dict:
    # One file stops all unattended motion, with no process to find and kill.
    # Anyone in the lab can create it; the scheduler checks before every decision.
    pause = STATE / "scheduler.pause"
    if pause.exists():
        reason = pause.read_text().strip() or "no reason given"
        return {"paused": reason, "clear_with": f"rm {pause}"}
    task = queue.next_candidate()
    if not task:
        held = queue.held()
        return {"idle": "no candidate waiting", **({"held": held} if held else {})}
    spec = queue.definition(task["name"])
    arm = spec.get("arm", "arm1")

    line = leases.queue_status(arm).get(arm, {})
    if line.get("waiting") or line.get("kept_for"):
        return {"waiting": f"people are waiting for {arm}; replays use only arms nobody wants"}
    held = leases.all_leases().get(arm)
    if held:
        return {"waiting": f"{arm} is leased by {held['holder']} "
                           f"({held['purpose'] or 'no purpose given'})"}
    ready, remaining = budget_ready(arm, interval_s)
    if not ready:
        return {"waiting": f"launch budget: {remaining / 3600:.1f} h before the next "
                           f"replay session on {arm}", "task": task["name"]}
    if dry_run:
        return {"would_run": task["name"], "arm": arm}

    # A replay on a camera whose calibration is wrong proves nothing about the task.
    try:
        from hub import calibrate
        cam_state = calibrate.status().get(spec.get("camera", "side"), {})
    except Exception as exc:                            # noqa: BLE001
        cam_state = {"state": f"unknown ({str(exc)[:80]})"}
    if cam_state.get("state") != "registered":
        return {"waiting": f"camera {spec.get('camera', 'side')}: {cam_state.get('state')}; replays wait for a "
                           f"calibration that passes its physical checks", "task": task["name"],
                "calibration": cam_state}

    from hub import disk
    room = disk.free_gb()
    if room < disk.REPLAY_MIN_GB:
        return {"waiting": f"only {room:.1f} GB free on disk; a replay needs "
                           f"{disk.REPLAY_MIN_GB:.0f} GB", "task": task["name"]}

    # A replay in the dark proves nothing a daytime replay would: the cameras see
    # little, the agent cannot check its work, and a task that needs vision fails
    # for the light. Measured, deterministic: below the threshold the replay waits
    # for the next slot and the launch budget is not spent.
    light = bench_brightness(spec)
    if light["dark"]:
        return {"waiting": f"the bench is dark (mean brightness {light['mean']:.0f}/255 on "
                           f"{light['camera']}, needs {DARK_BELOW}); the replay waits for light",
                "task": task["name"], "brightness": light}

    record_launch(arm, task["name"])
    queue.set_status(task["name"], "running")
    result = run_trial(task, agent_command, float(spec.get("timeout_s", 600)), workspace)
    result["brightness"] = light
    queue.set_status(task["name"], "candidate")
    settled = settle(task["name"])
    return {"trial": result, "settled": settled}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent", default="codex exec -m gpt-6-astra " + shlex.join(
                            agentenv.SANDBOX_FLAGS),
                        help="command that runs one agent session; the prompt is appended")
    parser.add_argument("--workspace", type=Path,
                        default=ROOT / "api")
    parser.add_argument("--launch-interval-s", type=float, default=LAUNCH_INTERVAL_S,
                        help="minimum gap between replay sessions on one arm")
    parser.add_argument("--poll-s", type=float, default=60.0)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--dry-run", action="store_true",
                        help="decide, and report the decision, without launching")
    args = parser.parse_args()

    command = shlex.split(args.agent)
    recovered = recover_interrupted()
    if recovered:
        print(json.dumps({"recovered": recovered}), flush=True)
    while True:
        outcome = tick(command, args.launch_interval_s, args.workspace, args.dry_run)
        print(json.dumps({"unix_s": round(time.time(), 1), **outcome})[:1200], flush=True)
        (STATE / "scheduler.json").write_text(json.dumps(
            {"unix_s": time.time(), "last": outcome}, default=str, indent=2) + "\n")
        if args.once:
            return 0
        time.sleep(args.poll_s)


if __name__ == "__main__":
    raise SystemExit(main())
