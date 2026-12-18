"""Keep one `armd` per configured arm and one `camd` per configured camera, always.

Arms come and go: a fourth arm gets bolted on, a bus is unplugged, a camera is
re-mounted. The supervisor reads the configuration every cycle and makes the set
of running children match it — starting what is missing, restarting what died,
stopping what was removed. Adding an arm therefore means dropping a JSON file in
`arms/`; nothing has to be restarted by hand.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import registry  # noqa: E402

STATE = ROOT / "state"
PYTHON = sys.executable


PIDS = STATE / "pids"
CRASH_LOOPS = STATE / "crash_loops.json"
CRASH_LOOP_STARTS = 5            # a child started this many times ...
CRASH_LOOP_WINDOW_S = 600.0      # ... within this long keeps dying: said once, with the error, until it runs this long


def _cmdline(pid: int) -> list[str]:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().decode().split("\0")[:-1]
    except OSError:
        return []


class Child:
    """One supervised process, which may outlive the supervisor that started it.

    Each child records its pid and argv. A new supervisor adopts a child whose pid is
    alive and still running exactly that argv, instead of starting a second copy —
    which is what used to happen, and why three camera brokers once fought over one
    camera. Above all it means replacing the supervisor never restarts an arm server.
    """

    def __init__(self, key: str, argv: list[str], log: Path):
        self.key, self.argv, self.log = key, argv, log
        self.proc: subprocess.Popen | None = None
        self.pid: int | None = None
        self.started_s = 0.0
        self.restarts = -1
        self.starts: list[float] = []                 # this supervisor's starts of it within CRASH_LOOP_WINDOW_S
        self.pidfile = PIDS / f"{key.replace(':', '_')}.json"

    def adopt(self) -> bool:
        try:
            record = json.loads(self.pidfile.read_text())
        except (OSError, json.JSONDecodeError):
            return False
        pid = int(record.get("pid", 0))
        if pid and record.get("argv") == self.argv and _cmdline(pid) == self.argv:
            self.pid, self.started_s, self.restarts = pid, float(record.get("started_s", 0)), 0
            return True
        return False

    def alive(self) -> bool:
        if self.proc is not None:
            return self.proc.poll() is None
        return bool(self.pid) and _cmdline(self.pid) == self.argv

    def start(self) -> None:
        self.log.parent.mkdir(parents=True, exist_ok=True)
        handle = self.log.open("a")
        self.proc = subprocess.Popen(self.argv, stdout=handle, stderr=subprocess.STDOUT,
                                     start_new_session=True, cwd=str(ROOT),
                                     preexec_fn=None if arm_critical(self.key) else _background)
        self.pid = self.proc.pid
        self.started_s = time.time()
        self.restarts += 1
        self.starts = [t for t in self.starts if self.started_s - t < CRASH_LOOP_WINDOW_S] + [self.started_s]
        try:
            PIDS.mkdir(parents=True, exist_ok=True)
            tmp = self.pidfile.with_name(self.pidfile.name + ".tmp")
            tmp.write_text(json.dumps({"pid": self.pid, "argv": self.argv,
                                       "started_s": self.started_s}))
            os.replace(tmp, self.pidfile)
        except OSError as exc:
            print(json.dumps({"event": "pid record failed", "child": self.key,
                              "error": str(exc)}), flush=True)

    def code_changed(self) -> bool:
        """Whether code this child runs was edited after it started.

        Any hub module counts, because they import each other: the arm proxy kept
        checking leases with the old code after leases.py changed. The one
        exception is the arm bring-up, which owns the arm server — it restarts only
        when its own file changes, so an unrelated edit never drops an arm.
        """
        script = next((Path(a) for a in self.argv if a.endswith(".py")), None)
        try:
            if not script or not script.is_file():
                return False
            if script.name == "coned.py":
                return script.stat().st_mtime > self.started_s
        except OSError:                                   # unreadable while an experiment seals hub/
            return False
        # a child outside hub/ (the lab's monitor screen, admin/site/) also restarts when its own file changes
        return max(code_signature(), script.stat().st_mtime) > self.started_s

    def stop(self) -> None:
        if self.alive() and self.pid:
            try:
                os.killpg(os.getpgid(self.pid), signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
        self.proc, self.pid = None, None
        self.pidfile.unlink(missing_ok=True)


def desired() -> dict[str, list[str]]:
    """key -> argv, for everything that should be running right now."""
    want: dict[str, list[str]] = {}
    for profile in registry.arms():
        if profile.get("_status", "").startswith("placeholder"):
            continue
        if profile.get("driver") == "so101":
            # labb's resident SO-101 API owns the serial bus (started from so101_control,
            # or by "server_argv" here); the hub only publishes its state.
            if profile.get("server_argv"):
                want[f"so101-api:{profile['name']}"] = list(profile["server_argv"])
            want[f"armd:{profile['name']}"] = [PYTHON, str(ROOT / "hub/so101.py"), "--arm", profile["name"]]
            continue
        want[f"coned:{profile['name']}"] = [
            PYTHON, str(ROOT / "hub/coned.py"), "--arm", profile["name"]]
        want[f"proxy:{profile['name']}"] = [
            PYTHON, str(ROOT / "hub/armproxy.py"), "--arm", profile["name"]]
        want[f"armd:{profile['name']}"] = [
            PYTHON, str(ROOT / "hub/armd.py"), "--arm", profile["name"]]
    # One broker per configured camera, plugged in or not. Deciding by enumerating
    # USB every cycle was slow, competed with the brokers for the devices, and
    # failed outright when the supervisor was started from another environment —
    # which left both brokers running unsupervised. The broker waits for its camera.
    for udid, cfg in registry.DEVICES["cameras"].items():
        want[f"camd:{cfg['name']}"] = [
            PYTHON, str(ROOT / "hub/camd.py"), "--camera", cfg["name"], "--fps", "4"]
    want["shipper"] = [PYTHON, str(ROOT / "hub/shipper.py"), "--interval-s", "900"]
    # The lab's external monitor: what is going wrong, then every camera (admin/site/problem_screen.py). It belongs to
    # the site (site.json "problem_screen"), so only a lab that has one runs it. Supervised like everything else it
    # comes back when it dies and when its code changes; it used to be started by hand, and every edit to it meant
    # someone restarting it - seven times on 2026-12-15 alone (operator: 常に更新されるようにできない？).
    if registry.site().get("problem_screen"):
        want["problem-screen"] = [PYTHON, str(ROOT / "admin/site/problem_screen.py")]
    # Members with accounts of their own cannot write shared/: their promotion requests are
    # taken in here, as the operator, within half a minute (hub/promote.py --watch).
    want["promotions"] = [PYTHON, str(ROOT / "hub/promote.py"), "--watch", "--interval-s", "30"]
    # The scheduler only ever acts on a task somebody claimed, on a free arm, once
    # per half day per arm, and stops entirely while state/scheduler.pause exists.
    # Deletes staged copies the archive has verified, and nothing else; a cycle
    # that cannot reach the lab server deletes nothing and tries again later.
    # SAM, in the hub's own environment so a model install never touches the arm's.
    vision_python = ROOT / "vision-env" / "bin" / "python"
    if vision_python.is_file() and (ROOT / "models" / "mobile_sam.pt").is_file():
        want["segmentd"] = [str(vision_python), str(ROOT / "hub/segmentd.py")]
    # Is each camera still where its calibration says? Nothing moves; a registration
    # that keeps failing is withdrawn and the operator is told.
    want["calibration-watch"] = [PYTHON, str(ROOT / "hub/calibrate.py"), "--watch",
                                 "--interval-h", "6"]
    # Every 15 minutes, like the shipper: at six hours the copies already sent piled up to 2 GB between passes
    # while the disk sat at 99% and the recorder stopped (2026-12-06).
    want["prune"] = [PYTHON, str(ROOT / "hub/prune.py"), "--interval-s", "900"]
    # Everyone's pictures, arrays and video go to the archive on their own, and the copy here is deleted
    # once the archive's checksum matches (hub/offload.py; operator, firstbench, 2026-12-01).
    want["offload"] = [PYTHON, str(ROOT / "hub/offload.py"), "--all", "--interval-s", "3600"]
    # Members' agents read their own records in the archive: they ask, this fetches (hub/archive.py).
    want["archive"] = [PYTHON, str(ROOT / "hub/archive.py"), "--watch"]
    want["digest"] = [PYTHON, str(ROOT / "hub/digest.py"), "--daily-at", "18:00"]
    # The last minutes of every camera, kept as labelled clips when something happens
    # (an outcome, a stop, mark_event): the error-detection dataset (hub/clips.py).
    want["clips"] = [PYTHON, str(ROOT / "hub/clips.py"), "--watch"]
    # A bench members cannot reach directly keeps a reverse tunnel to their jump host (hub/relay.py).
    try:
        if json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("relay"):
            want["relay"] = [PYTHON, str(ROOT / "hub/relay.py"), "--watch"]
    except (OSError, ValueError):
        pass
    # Videos of tasks that worked (hub/videos.py): the queue, the renderer, the announcement.
    want["videos"] = [PYTHON, str(ROOT / "hub/videos.py"), "--watch"]
    # Replies under those videos in Slack become feedback a Claude Code session acts on (hub/feedback.py).
    want["feedback"] = [PYTHON, str(ROOT / "hub/feedback.py"), "--watch"]
    # A bench with room records every camera for the whole of each leased session (hub/recorder.py).
    try:
        if json.loads((ROOT / "site" / "registry" / "site.json").read_text()).get("record_sessions"):
            want["recorder"] = [PYTHON, str(ROOT / "hub/recorder.py"), "--watch"]
    except (OSError, ValueError):
        pass
    # Each new lesson linked to the moment in the session log it came from (hub/sources.py).
    want["sources"] = [PYTHON, str(ROOT / "hub/sources.py"), "--watch"]
    # Who ran which coding agent with which model (monitor + state/agent_sessions.jsonl).
    want["agent-sessions"] = [PYTHON, str(ROOT / "hub/agent_sessions.py"), "--watch"]
    # The bench light: on when it is dark and someone starts an agent, off when idle.
    # Waits harmlessly until the bulb's local key is in state/secrets/light.json.
    light_python = ROOT / "tuya-env" / "bin" / "python"
    if light_python.is_file() and (ROOT / "site" / "registry" / "light.json").is_file():
        want["light"] = [str(light_python), str(ROOT / "hub/light.py"), "--auto"]
    # Twice a day: find the sessions that look like a task working and nominate
    # them. An agent is started only when there is something worth reading.
    want["review"] = [PYTHON, str(ROOT / "hub/review.py"), "--nominate",
                      "--since-hours", "12", "--interval-h", "12"]
    want["gpu-onboarding"] = [PYTHON, str(ROOT / "hub/gpuonboard.py"), "--poll-s", "300"]
    site = json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    want["scheduler"] = [PYTHON, str(ROOT / "hub/scheduler.py"), "--poll-s", "120"]
    # Several sites are one lab: shared code, knowledge and methods travel (hub/sync.py).
    want["sync"] = [PYTHON, str(ROOT / "hub/sync.py"), "--interval-s", "900"]
    if site.get("role", "home") != "home":
        # A member site runs its own arm, cameras, leases, calibration and monitor.
        # The archive (reached from home), the review of sessions and the
        # unattended replays stay at home until this site has its own agents set up.
        for key in ("shipper", "prune", "offload", "archive", "review", "gpu-onboarding", "scheduler"):
            want.pop(key, None)
    if not (site.get("archive") or {}).get("destination"):
        # A lab with no archive of its own (site.json "archive"): nothing is sent, so nothing is deleted either.
        for key in ("shipper", "prune", "offload", "archive"):
            want.pop(key, None)
    if not site.get("gpu"):
        want.pop("gpu-onboarding", None)                 # no cluster to bring members onto (site.json "gpu")
    return want


def reap_adopted(children: dict) -> int:
    """Collect the exit of children this process did not start itself.

    The supervisor re-executes itself when the hub's code changes and adopts the children that were running; they
    are still this process's children, but no Popen object waits for them, so each one that later exited stayed
    in the process table as a zombie (1,848 of them on firstbench by 2026-12-02, forty-odd per reload). Only
    processes that are ours, dead, and not held by a Popen of this run are collected."""
    mine = {c.proc.pid for c in children.values() if getattr(c, "proc", None) is not None}
    me, reaped = os.getpid(), 0
    for entry in os.scandir("/proc"):
        if not entry.name.isdigit() or int(entry.name) in mine:
            continue
        try:
            fields = Path(entry.path, "stat").read_text().rsplit(")", 1)[1].split()
        except (OSError, IndexError):
            continue
        if fields[0] == "Z" and int(fields[1]) == me:
            try:
                os.waitpid(int(entry.name), os.WNOHANG)
                reaped += 1
            except OSError:
                pass
    return reaped


def last_error(log: Path, tail_bytes: int = 20000) -> str:
    """The last error line in a child's log: what to read first about why it keeps stopping."""
    import re
    try:
        with log.open("rb") as f:
            f.seek(0, 2)
            f.seek(max(0, f.tell() - tail_bytes))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines):
        text = line.strip()
        if re.match(r"^[\w.]+(Error|Exception|Exit)\b", text) or re.search(r"\b(error|Error|ERROR)\b", text):
            return text[:300]
    return lines[-1].strip()[:300] if lines else ""


def _crash_loops() -> dict:
    try:
        return json.loads(CRASH_LOOPS.read_text())
    except (OSError, ValueError):
        return {}


def note_crash_loop(child: "Child") -> dict | None:
    """A child that keeps stopping is said once per episode, on the lab board and in state/crash_loops.json (the
    monitor reads it), with the last error in its log. firstbench, 2026-12-11: gpu-onboarding stopped on one member's
    unreadable settings and was started again every 10 s for six hours, 2000 times, and nobody knew. Nothing is
    held back: the child goes on being restarted as before."""
    if len(child.starts) < CRASH_LOOP_STARTS:
        return None
    loops = _crash_loops()
    known = child.key in loops
    record = {"child": child.key, "starts": len(child.starts), "window_s": CRASH_LOOP_WINDOW_S,
              "since_s": loops.get(child.key, {}).get("since_s", child.starts[0]), "last_s": child.started_s,
              "last_error": last_error(child.log),
              "log": str(child.log.relative_to(ROOT)) if child.log.is_relative_to(ROOT) else str(child.log)}
    loops[child.key] = record
    tmp = CRASH_LOOPS.with_name(CRASH_LOOPS.name + ".tmp")
    tmp.write_text(json.dumps(loops, indent=1) + "\n")
    os.replace(tmp, CRASH_LOOPS)
    if not known:
        try:
            from hub import notes
            notes.post("supervisor", f"[crash loop] {child.key} was started {record['starts']} times in "
                                     f"{round(CRASH_LOOP_WINDOW_S / 60)} min and keeps stopping. Last error: "
                                     f"{record['last_error'] or '(none in its log)'} (log: {record['log']})",
                       tag="crash-loop")
        except Exception as exc:                     # noqa: BLE001 - the record above is what counts
            print(json.dumps({"event": "crash loop note failed", "error": str(exc)[:200]}), flush=True)
    return record


def clear_crash_loop(child: "Child") -> bool:
    """A child that has run CRASH_LOOP_WINDOW_S since its last start is no longer in a crash loop."""
    loops = _crash_loops()
    if child.key not in loops or time.time() - child.started_s < CRASH_LOOP_WINDOW_S:
        return False
    loops.pop(child.key)
    tmp = CRASH_LOOPS.with_name(CRASH_LOOPS.name + ".tmp")
    tmp.write_text(json.dumps(loops, indent=1) + "\n")
    os.replace(tmp, CRASH_LOOPS)
    return True


def write_status(children: dict) -> None:
    tmp = STATE / "supervisor.json.tmp"
    tmp.write_text(json.dumps({
        "unix_s": time.time(),
        "children": {k: {"alive": c.alive(), "restarts": c.restarts,
                         "uptime_s": round(time.time() - c.started_s, 1) if c.alive() else 0}
                     for k, c in children.items()}}, indent=2))
    os.replace(tmp, STATE / "supervisor.json")


def code_signature() -> float:
    """Newest modification time across the hub's own code. A file that cannot be read
    (a sealed experiment closes hub/ for a run, 2026-11-02) counts as unchanged."""
    times = []
    for path in (ROOT / "hub").glob("*.py"):
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(times) if times else 0.0


BACKGROUND_NICE = 10


def arm_critical(key: str) -> bool:
    """Children that talk to an arm and must not wait for the CPU.

    partnerlab, 2026-11-07: with the camera brokers, the live page, the recorder and clip
    encoding on 8 cores (load 33, 0% idle) the SO-101 bus reads started missing replies
    ("no status packet", "unexpected ID or payload length") and moves stopped mid-way.
    Everything else now runs at nice +BACKGROUND_NICE, so the arm's server gets the CPU first."""
    return key.split(":")[0] in ("coned", "proxy", "armd", "so101-api", "calibration-watch", "scheduler")


def _background() -> None:
    os.nice(BACKGROUND_NICE)


def used_by_bench_work(key: str) -> bool:
    """Children a trial on a leased arm runs through: the arm's servers, the cameras
    it captures from, and SAM. Everything else (log watchers, recorders, the archive,
    the page) can be replaced mid-trial: waiting for the lease kept the hand-chain
    escalation on 11:25 code for hours while an agent held arm1 (2026-10-22). The
    scheduler counts too: the lease may be its own unattended replay."""
    # calibration-watch too: it may hold the arm itself (recalibration), and killing it
    # mid-move left the arm halfway to zero with a flask in the jaws (2026-10-24).
    return key.split(":")[0] in ("coned", "proxy", "armd", "so101-api", "camd", "segmentd", "calibration-watch",
                                 "scheduler")


def any_arm_leased() -> bool:
    from hub import leases
    try:
        return bool(leases.all_leases())
    except Exception:                                # noqa: BLE001 - unknown means wait
        return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--interval-s", type=float, default=10.0)
    parser.add_argument("--with-monitor", action="store_true",
                        help="also run the shared page")
    parser.add_argument("--monitor-port", type=int, default=8090)
    args = parser.parse_args()
    # Every service it starts inherits its groups; without wetrobo-ops none of them can
    # read a member's work (2026-10-20: started from a shell older than the group).
    from hub import members
    members.ensure_group([PYTHON, *sys.argv])

    children: dict[str, Child] = {}
    if args.with_monitor:
        children["monitor"] = Child("monitor",
                                    [PYTHON, str(ROOT / "hub/monitor.py"),
                                     "--port", str(args.monitor_port)],
                                    STATE / "monitor.log")
        children["monitor"].adopt()

    # The supervisor used to run whatever desired() said when it started, forever:
    # editing this file changed nothing until someone restarted it by hand, and
    # nobody did, so services added later simply never ran. Now a code change is
    # noticed: the supervisor replaces itself (adopting its children) and restarts
    # each child whose code changed — except, while any arm is leased, the ones the
    # trial runs through (used_by_bench_work); those wait for the lease to end.
    started_code = code_signature()

    def bench_signature() -> float:
        """Newest change to the bench's hardware description: cameras, arms, calibration."""
        paths = [ROOT / "site" / "registry" / "devices.json", *(ROOT / "site" / "arms").glob("*.json"),
                 *(ROOT / "site" / "registry" / "calibration").glob("*.json")]
        newest = max((p.stat().st_mtime for p in paths if p.is_file()), default=0.0)
        # which cameras have a feed changes the facts too: a camera with no feed is
        # left out of every agent's instructions until it streams again
        return (newest, tuple(sorted(registry.live_camera_names())))
    bench_seen = None

    def shutdown(*_):
        # Children keep running and the next supervisor adopts them: stopping the
        # supervisor must never be a way to drop an arm.
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)

    try:
        while True:
            leased = any_arm_leased()
            stale = [k for k, c in children.items()
                     if c.code_changed() and not (leased and used_by_bench_work(k))]
            if code_signature() > started_code:
                held = [k for k, c in children.items() if c.code_changed() and k not in stale]
                print(json.dumps({"event": "reload", "restarting": stale, "held_for_lease": held}),
                      flush=True)
                for key in stale:
                    children[key].stop()
                os.execv(PYTHON, [PYTHON, *sys.argv])
            # children held back while an arm was leased (adopted with their old start
            # time) are restarted here once the lease ends
            for key in stale:
                print(json.dumps({"event": "restart for new code", "child": key}), flush=True)
                children[key].stop()
            # A camera added, replaced or recalibrated: every agent's instructions get
            # the new facts now (camd brokers follow from desired() below, the monitor
            # and the agents' tools read the registry live).
            if bench_signature() != bench_seen:
                bench_seen = bench_signature()
                try:
                    from hub import workspace
                    refreshed = workspace.refresh_robot_facts()
                    if refreshed:
                        print(json.dumps({"event": "robot facts refreshed", "workspaces": refreshed}), flush=True)
                except Exception as exc:                # noqa: BLE001
                    print(json.dumps({"event": "robot facts refresh failed", "error": str(exc)[:200]}), flush=True)
            reap_adopted(children)
            want = desired()
            if args.with_monitor:
                want["monitor"] = children["monitor"].argv

            for key in list(children):
                if key not in want:
                    print(json.dumps({"event": "stop", "child": key}), flush=True)
                    children.pop(key).stop()

            for key, argv in want.items():
                child = children.get(key)
                if child is None:
                    child = Child(key, argv, STATE / f"{key.replace(':', '_')}.log")
                    children[key] = child
                    if child.adopt():
                        print(json.dumps({"event": "adopt", "child": key,
                                          "pid": child.pid}), flush=True)
                if child.argv != argv:
                    child.stop()
                    child.argv = argv
                if not child.alive():
                    child.start()
                    print(json.dumps({"event": "start", "child": key,
                                      "restarts": child.restarts}), flush=True)
                    try:
                        if note_crash_loop(child):
                            print(json.dumps({"event": "crash loop", "child": key,
                                              "starts": len(child.starts)}), flush=True)
                    except OSError as exc:
                        print(json.dumps({"event": "crash loop record failed", "error": str(exc)}), flush=True)
                else:
                    try:
                        clear_crash_loop(child)
                    except OSError:
                        pass

            # A full disk once killed the supervisor here, leaving every service
            # unsupervised. Failing to write a status file is not a reason to stop.
            try:
                STATE.mkdir(parents=True, exist_ok=True)
                write_status(children)
            except OSError as exc:
                print(json.dumps({"event": "status write failed", "error": str(exc)}),
                      flush=True)
            time.sleep(args.interval_s)
    except KeyboardInterrupt:
        for child in children.values():
            child.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
