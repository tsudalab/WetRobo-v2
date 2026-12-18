"""SO-101 under the hub: the lab's `Arm` interface on top of labb's so101_control.

The SO-101's own low layer — Feetech servos on USB serial, its kinematics, guarded
segments, contact-gated closing, the resident HTTP API at :8091 — is labb's and stays
as it is (sites/labb/... in tsudalab/WetRobo-v2, running from ~/src/google/so101_control).
This module is the thin layer that makes it answer to the same calls as firstbench's Piper:

    arm = Arm("arm1")            # hub.motion.Arm returns an SO101Arm when the profile
                                 # says "driver": "so101"
    arm.q(), arm.ee(), arm.tool_axis(), arm.gripper(), arm.state()
    arm.move_by(dx, dy, dz) / arm.move_to(xyz) / arm.move_joints_to(q)
    arm.grip(ratio) / arm.go_home() / arm.park() / arm.go_zero() / arm.stop()
    arm.approach(moves, ...) / arm.grasp_lift(...)   # labb's batched phases, unchanged

so the lab's skills, check tools and knowledge apply here; only what differs between
robots (units, limits, the controller) lives below this line. Units at this boundary
are the hub's: radians, metres, gripper ratio 0 (closed) .. 1 (open).

Built here on the API's own ops (2026-11-04, so firstbench's skills run on a new SO-101 bench
instead of being rewritten): `hop` (up, over, down as move_by segments), `roll_tool` /
`roll_tool_by` (the wrist_roll joint), `descend_until_contact` (short downward move_by
steps over a reviewed floor, stopping when a step falls short of its target or the servo
load rises), `plan_contact_descent` (the plan `descend_until_contact` would run).

Not provided (the arm has no sixth axis; say so rather than fake it): `tool_axis=`
pointing for move_to / `point_tool`, `plan_path` / `move_path`, `down_axis`. UNSUPPORTED
lists them so the agents' instructions can mark the skills that need them.
"""
from __future__ import annotations

import json
import math
import time
import uuid
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np

JOINTS = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll"]
MAX_CARTESIAN_M = 0.08          # labb's API: one move_by is at most 80 mm
MAX_JOINT_STEP_DEG = 20.0       # labb's API: one reviewed joint segment is at most 24 degrees
JOINT_DEADBAND_DEG = 1.0        # a joint closer than this to its target is left alone
UNSUPPORTED = ("point_tool", "plan_path", "move_path", "down_axis", "tool_axis")
CONTACT_STEP_M = 0.004          # one descent step: small enough that a stop is a touch, not a push
CONTACT_LOAD_RISE = 1.6         # a step whose peak load is this many times the free-motion baseline is a contact


class MotionRefused(RuntimeError):
    pass


class SO101Arm:
    def __init__(self, name: str, profile: dict, token: str | None = None):
        self.name, self.profile, self.token = name, profile, token
        self.url = profile.get("api_url", "http://127.0.0.1:8091").rstrip("/")
        self.open_percent = float(profile.get("gripper_open_percent", 40.0))
        self.side = "right"

    # ---- transport ----------------------------------------------------------------
    def _call(self, path: str, body: dict | None = None, timeout: float = 15.0) -> dict:
        data = None if body is None else json.dumps(body, allow_nan=False).encode()
        req = Request(f"{self.url}/v1/{path}", data=data, headers={"Content-Type": "application/json"})
        try:
            with urlopen(req, timeout=timeout) as resp:
                return json.load(resp)
        except HTTPError as exc:
            raise MotionRefused(f"SO-101 API {path}: HTTP {exc.code}: {exc.read().decode()[:300]}") from exc

    def _check_lease(self) -> None:
        from hub import leases
        if not leases.required():                       # one robot on this bench: no lease
            return
        held = leases.active(leases.connect(), self.name)
        if not held:
            raise MotionRefused(f"{self.name} is not leased; acquire_arm first")
        if self.token is not None and held.get("token") not in (self.token, leases._digest(self.token)):
            raise MotionRefused(f"{self.name} is leased by {held.get('holder')}, not by this token")

    def run(self, steps: list[dict], key: str | None = None, timeout: float = 180.0) -> dict:
        """Steps in labb's schema, executed as one job (no LLM between them).

        The API keeps STOP after any failed job (a refused plan as much as a guard trip) and
        answers 409 until resumed. One resume and one retry here, so a refused plan does not
        need a person (the operator's rule: a stop, then recover by yourself; 2026-10-24).
        Resume itself checks the arm — calibrated, every joint holding, no fault — and
        refuses otherwise, which is then reported as is."""
        self._check_lease()
        try:
            job = self._call("actions", {"steps": steps, "idempotency_key": key or uuid.uuid4().hex})
        except MotionRefused as exc:
            if "STOP requested" not in str(exc):
                raise
            resumed = self._call("resume", {})
            if not resumed.get("resumed"):
                raise MotionRefused(f"SO-101 is stopped and would not resume: {resumed}") from exc
            job = self._call("actions", {"steps": steps, "idempotency_key": uuid.uuid4().hex})
        deadline = time.monotonic() + timeout
        while job.get("status") in ("queued", "running"):
            if time.monotonic() > deadline:
                raise TimeoutError(f"job {job.get('id')} still running; query it or stop, do not resubmit")
            time.sleep(0.1)
            job = self._call(f"jobs/{job['id']}")
        if job.get("status") not in ("done", "succeeded", "completed"):
            raise MotionRefused(f"SO-101 job {job.get('id')} ended {job.get('status')}: {str(job.get('error') or job)[:300]}")
        return job

    # ---- reading ------------------------------------------------------------------
    def state(self) -> dict:
        s = self._call("state")
        pos = s.get("position", {})
        return {"q_rad": self.q(s), "ee_xyz_m": s.get("tip_model_m"), "tool_axis": s.get("tool_axis_model"),
                "gripper_ratio": self.gripper(s), "stopped": s.get("stopped"), "age_s": s.get("age_s"),
                "raw_position": pos, "frame": s.get("pose_frame")}

    def q(self, s: dict | None = None) -> np.ndarray:
        pos = (s or self._call("state")).get("position", {})
        return np.radians([float(pos[j]) for j in JOINTS])

    def ee(self, s: dict | None = None) -> np.ndarray:
        return np.asarray((s or self._call("state"))["tip_model_m"], float)

    def tool_axis(self, s: dict | None = None) -> np.ndarray:
        return np.asarray((s or self._call("state"))["tool_axis_model"], float)

    def gripper(self, s: dict | None = None) -> float:
        pos = (s or self._call("state")).get("position", {})
        return float(np.clip(float(pos.get("gripper", 0.0)) / self.open_percent, 0.0, 1.0))

    # ---- moving -------------------------------------------------------------------
    def move_by(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, *, tolerance_m: float = 0.008,
                keep_pitch: bool = False, pitch_deg: float | None = None, dpitch_deg: float | None = None,
                tool_axis=None, **options) -> dict:
        """Straight-line tool move. The tool's pitch (lift + elbow + wrist flex, degrees) is free,
        kept (keep_pitch), set (pitch_deg) or changed by dpitch_deg; with no displacement this
        re-points the tool in place. The SO-101 has no wrist yaw, so a full tool_axis is not offered."""
        if tool_axis is not None:
            raise MotionRefused("tool_axis pointing is not available on the SO-101 (5 joints); "
                                "use pitch_deg / dpitch_deg, keep_pitch or joints")
        d = np.array([dx, dy, dz], float)
        n = max(1, math.ceil(np.linalg.norm(d) / MAX_CARTESIAN_M))
        step = {"op": "move_by", "tolerance_m": float(np.clip(tolerance_m, 0.003, 0.02))}
        if keep_pitch:
            step["keep_pitch"] = True
        if pitch_deg is not None:
            step["pitch_deg"] = float(pitch_deg)
        if dpitch_deg is not None:
            step["dpitch_deg"] = float(dpitch_deg) / n
        if pitch_deg is not None or dpitch_deg is not None:
            step["max_passes"] = int(options.get("max_passes", 6))
        # the API refuses any move whose tool point goes down without the reviewed floor; joint
        # moves carried the profile's floor, straight-line moves did not (partnerlab calibration,
        # 2026-11-07: every offset with a downward part was skipped)
        floor = options.get("tip_floor_z_m", self.profile.get("tip_floor_z_m"))
        if floor is not None:
            step["tip_floor_z_m"] = float(floor)
        steps = [{**step, "dx": float(d[0] / n), "dy": float(d[1] / n), "dz": float(d[2] / n)} for _ in range(n)]
        return self.run(steps)

    def tool_pitch(self, s: dict | None = None) -> float:
        """Current tool pitch in the API's degrees (shoulder_lift + elbow_flex + wrist_flex)."""
        pos = (s or self._call("state")).get("position", {})
        return float(sum(float(pos[n]) for n in ("shoulder_lift", "elbow_flex", "wrist_flex")))

    def tilt_tool(self, dpitch_deg: float, **options) -> dict:
        """Tilt the tool by dpitch_deg about its current tip position (no translation). The
        Piper's point_tool(axis) needs a sixth joint; this is the part the SO-101 can do."""
        return self.move_by(0.0, 0.0, 0.0, dpitch_deg=dpitch_deg, **options)

    def move_to(self, xyz, tool_axis=None, **options) -> dict:
        target = np.asarray(xyz, float)
        return self.move_by(*(target - self.ee()), tool_axis=tool_axis, **options)

    def move_joints_to(self, target_q, duration_s: float | None = None, *, tip_floor_z_m: float | None = None,
                       simultaneous: bool = False, **_) -> dict:
        """Joint target in radians. A move whose tool point goes down needs the reviewed floor
        (tip_floor_z_m, model frame) — the API refuses a descent without one.

        The API also refuses one step that carries the tool point further than its
        maximum_tip_displacement_m (0.1 m), checked before that step moves anything; with the
        arm stretched, a 20-degree shoulder segment does (partnerlab, 2026-11-07, on the way
        home). The rest of the move is then sent again from where the arm is, in segments
        half as large, a few times over."""
        target = np.degrees(np.asarray(list(target_q)[:len(JOINTS)], float))
        split = 1
        while True:
            try:
                return self._joint_segments(target, MAX_JOINT_STEP_DEG / split, tip_floor_z_m, simultaneous)
            except MotionRefused as exc:
                if "spatial envelope" not in str(exc) or split >= 16:
                    raise
                split *= 2

    def _joint_segments(self, target: np.ndarray, step_deg: float, tip_floor_z_m: float | None,
                        simultaneous: bool) -> dict:
        here = np.degrees(self.q())
        n = max(1, int(math.ceil(float(np.max(np.abs(target - here))) / step_deg)))
        floor = tip_floor_z_m if tip_floor_z_m is not None else self.profile.get("tip_floor_z_m")
        steps = []
        moving = [j for j, d in zip(JOINTS, np.abs(target - here)) if d >= JOINT_DEADBAND_DEG]
        if not moving:
            return {"result": "already at target", "steps": []}
        for i in range(1, n + 1):                        # a long move as segments the API accepts
            q = here + (target - here) * i / n
            # only the joints that actually change: a sub-degree "move" of a joint that is
            # already there is noise to the API's per-joint guards, not a command
            step = {"op": "move_joints", "target_deg": {j: float(v) for j, v in zip(JOINTS, q) if j in moving}}
            if floor is not None:
                step["tip_floor_z_m"] = float(floor)
            if simultaneous:                              # shoulder and elbow together (the API's own flag)
                step["simultaneous"] = True
            steps.append(step)
        return self.run(steps)

    def grip(self, ratio: float, settle_s: float = 0.0, *, duration_s: float | None = None,
             require_contact: bool = False) -> dict:
        step = {"op": "grip", "percent": float(np.clip(ratio, 0, 1) * self.open_percent)}
        if duration_s:
            step["speed_percent_s"] = float(np.clip(self.open_percent / duration_s, 1, 8))
        if require_contact:
            step["require_contact"] = True
        return self.run([step])

    def _pose(self, key: str) -> dict:
        deg = self.profile.get(key)
        if not deg:
            raise MotionRefused(f"{self.name} has no {key} in its profile; measure it on this bench first")
        return self.move_joints_to(np.radians(np.asarray(deg, float)))

    def go_home(self, duration_s: float | None = None) -> dict:
        return self._pose("home_deg")

    def park(self, duration_s: float | None = None) -> dict:
        return self._pose("rest_deg")

    def go_zero(self, duration_s: float | None = None) -> dict:
        """As on firstbench: the arm's reference pose, then home."""
        rest = self._pose("rest_deg")
        return {"zero": rest, "home": self.go_home()}

    def hold(self) -> None:
        pass                                            # the SO-101 controller holds its last target

    def stop(self, reason: str = "hub stop") -> dict:
        return self._call("stop", {"reason": reason})

    # ---- labb's batched phases, passed through ------------------------------------
    def approach(self, moves: list[dict], *, idempotency_key: str, open_percent: float = 28, **_) -> dict:
        return self.run([{"op": "grip", "percent": open_percent}, *moves, {"op": "observe"}], key=idempotency_key)

    def grasp_lift(self, *, idempotency_key: str, alignment: list[dict] | None = None, close_percent: float = 0,
                   lift_m: float = 0.035, speed_percent_s: float = 2, **_) -> dict:
        steps = list(alignment or []) + [
            {"op": "grip", "percent": close_percent, "speed_percent_s": speed_percent_s, "require_contact": True},
            {"op": "move_by", "dz": lift_m, "max_passes": 1, "tolerance_m": 0.008}, {"op": "observe"}]
        return self.run(steps, key=idempotency_key)

    # ---- the Piper-era calls, on the API's own ops ----------------------------------
    def hop(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, *, up_m: float = 0.03,
            floor_z_m: float | None = None, tolerance_m: float = 0.008, **_) -> dict:
        """Up by up_m, over by (dx, dy), then down to the end height dz below the start,
        as three move_by segments in one job. The descent needs the reviewed floor
        (floor_z_m, model frame); without one it stops at the start height."""
        z0 = float(self.ee()[2])
        down = up_m - dz
        steps = [{"op": "move_by", "dz": float(up_m), "tolerance_m": tolerance_m}]
        if dx or dy:
            steps.append({"op": "move_by", "dx": float(dx), "dy": float(dy), "tolerance_m": tolerance_m})
        if down > 0:
            floor = float(floor_z_m) if floor_z_m is not None else z0
            steps.append({"op": "move_by", "dz": -float(down), "tolerance_m": tolerance_m, "tip_floor_z_m": floor})
        return self.run(steps)

    def roll_tool_by(self, delta_deg: float, **_) -> dict:
        """Turn the tool about its own axis: the wrist_roll joint, in degrees."""
        return self.run([{"op": "move_joints", "delta_deg": {"wrist_roll": float(delta_deg)}}])

    def roll_tool(self, target_deg: float, **_) -> dict:
        """Wrist roll to an absolute joint angle, in degrees."""
        q = self._call("state").get("position", {})
        return self.roll_tool_by(float(target_deg) - float(q.get("wrist_roll", 0.0)))

    def plan_contact_descent(self, max_m: float = 0.03, *, floor_z_m: float | None = None,
                             step_m: float = CONTACT_STEP_M) -> dict:
        z0 = float(self.ee()[2])
        floor = float(floor_z_m) if floor_z_m is not None else z0 - float(max_m)
        n = max(1, math.ceil(float(max_m) / step_m))
        return {"start_z_m": z0, "floor_z_m": floor, "steps": n, "step_m": float(max_m) / n,
                "stop_when": f"a step ends short of its target, or its peak load exceeds {CONTACT_LOAD_RISE}x the first step's"}

    def descend_until_contact(self, max_m: float = 0.03, *, floor_z_m: float | None = None,
                              step_m: float = CONTACT_STEP_M, **_) -> dict:
        """Go down in short steps until something stops the tool: the step ends short of
        its target (the controller's own within_tolerance) or the servo load during the
        step rises well above the first, free step. Each step is its own job so the
        controller's guards apply to each; the floor is the reviewed table height."""
        plan = self.plan_contact_descent(max_m, floor_z_m=floor_z_m, step_m=step_m)
        baseline = None
        done = []
        for i in range(plan["steps"]):
            job = self.run([{"op": "move_by", "dz": -plan["step_m"], "tolerance_m": 0.003, "max_passes": 1,
                             "tip_floor_z_m": plan["floor_z_m"]}])
            report = _find(job, "within_tolerance", "peak_load_raw", "peak_current_raw", "residual_m")
            load = report.get("peak_load_raw") or report.get("peak_current_raw")
            done.append({"step": i, **report, "z_m": float(self.ee()[2])})
            if load is not None and baseline is None:
                baseline = float(load)
            short = report.get("within_tolerance") is False
            loaded = load is not None and baseline and float(load) > CONTACT_LOAD_RISE * baseline
            if short or loaded:
                return {"contact": True, "reason": "short of target" if short else "load rise",
                        "descended_m": plan["start_z_m"] - float(self.ee()[2]), "steps": done, "plan": plan}
        return {"contact": False, "reason": "reached the floor without a stop",
                "descended_m": plan["start_z_m"] - float(self.ee()[2]), "steps": done, "plan": plan}

    def __getattr__(self, item):
        if item in UNSUPPORTED:
            raise MotionRefused(f"{item} is not available on the SO-101: it has five joints and no tool-axis "
                                f"pointing; use tilt_tool / move_by(pitch_deg=, dpitch_deg=), keep_pitch, roll_tool, hop "
                                f"and descend_until_contact instead")
        raise AttributeError(item)


def _find(obj, *keys: str) -> dict:
    """The first values of these keys anywhere in a job's report (the API nests a step's
    report under the job; the names are stable, the nesting is not)."""
    out: dict = {}
    stack = [obj]
    while stack and len(out) < len(keys):
        cur = stack.pop()
        if isinstance(cur, dict):
            for k, v in cur.items():
                if k in keys and k not in out:
                    out[k] = v
                elif isinstance(v, (dict, list)):
                    stack.append(v)
        elif isinstance(cur, list):
            stack.extend(cur)
    return out


def status_loop(name: str, profile: dict, period_s: float = 0.5) -> None:
    """armd for an SO-101: publish state/<arm>.json in the hub's field names for the
    monitor, the watcher and the scheduler."""
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    arm = SO101Arm(name, profile)
    out = root / "state" / f"{name}.json"
    while True:
        try:
            s = arm.state()
            body = {"arm": name, "unix_s": time.time(), "q_rad": [round(float(v), 5) for v in s["q_rad"]],
                    "ee_xyz_m": s["ee_xyz_m"], "gripper_ratio": round(s["gripper_ratio"], 4),
                    "stopped": s["stopped"], "driver": "so101", "frame": s["frame"]}
        except Exception as exc:                        # noqa: BLE001 - publish the failure
            body = {"arm": name, "unix_s": time.time(), "error": str(exc)[:200], "driver": "so101"}
        tmp = out.with_suffix(".tmp")
        tmp.write_text(json.dumps(body))
        tmp.replace(out)
        time.sleep(period_s)


if __name__ == "__main__":
    import argparse
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from hub import registry
    p = argparse.ArgumentParser()
    p.add_argument("--arm", required=True)
    a = p.parse_args()
    status_loop(a.arm, {x["name"]: x for x in registry.arms()}[a.arm])
