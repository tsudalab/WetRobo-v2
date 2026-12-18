"""The one motion surface agents are meant to use: say where, not how.

Writing joint targets and gains by hand is how a lab of agents wastes its arms.
Everything an agent should need is here, in displacements and poses, with the
parts that bite already handled:

* **IK that refuses to jump branches.** Asking for +25 mm once returned a solution
  25 cm away in joint space — correct kinematics, wrong arm. A solution whose
  joint change is out of proportion to the Cartesian move is rejected, with the
  joint-space alternative named in the message.
* **Segments the arm can actually track.** A command larger than ~0.15 rad per
  joint is split and chained from measured feedback.
* **Undershoot, corrected.** This arm reaches 30–100% of a commanded step
  depending on direction and size, so every move measures the residual and
  re-commands it until it is inside the tolerance the caller asked for.
* **The deadband, respected.** Below roughly 20 mrad or 10 mm nothing moves at
  all; such a request is reported as such instead of looking like a fault.
* **Guards untouched.** Torque limits, tracking stops and keep-outs are the
  kit's, and this module never relaxes them. There is no workspace box (removed
  by the operator on 2026-10-24; never add one back).

    from hub.motion import Arm
    arm = Arm("arm1")                       # lease is presented automatically
    arm.go_zero()                           # known start, before anything else
    arm.move_by(dz=0.05)                    # metres, in the robot frame
    arm.grip(1.0)                           # 0 closed, 1 open
    print(arm.state())
"""
from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
GRIPS = ROOT / "state" / "grips.jsonl"            # one line per grip() (Arm._note_grip)
GRIP_NOTES = ROOT / "state" / "motion"            # ... or <arm>-gripnote-<ns>.json here, from inside a sandbox
sys.path.insert(0, str(ROOT))


def grip_rows(since_s: float = 0.0, grips: Path | None = None, notes: Path | None = None) -> list[dict]:
    """Every grip written down since since_s, oldest first: state/grips.jsonl, and the grips made inside an agent's
    sandbox (state/motion/<arm>-gripnote-<ns>.json, the same row on its second line; these go to the archive with the
    motion records after a while)."""
    grips, notes = grips or GRIPS, notes or GRIP_NOTES
    rows = []
    try:
        for line in grips.read_text().splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    try:
        for path in notes.glob("*-gripnote-*.json"):
            try:
                rows.append(json.loads(path.read_text().splitlines()[-1]))
            except (OSError, ValueError, IndexError):
                continue
    except OSError:
        pass
    when = lambda r: float(r.get("unix_s") or 0)  # noqa: E731
    return sorted((r for r in rows if when(r) >= since_s), key=when)
from hub import armclient, registry  # noqa: E402

HOLD_KP, HOLD_KD = np.full(6, 2.5), np.full(6, 0.2)
MOTION_KP = np.array([7.0, 8.0, 8.0, 8.0, 9.0, 8.0])
MOTION_KD = np.array([0.4, 0.4, 0.4, 0.3, 0.3, 0.3])
TOOL_AXIS_TOLERANCE_DEG = 2.0
STOPS_RAD = 0.1                          # how far short of 0 the stops hold the arm
SITE_IN_LINK6 = (0.0, -1.57, 0.0)        # the MJCF *_arm_ee site, on link6
MAX_SEGMENT_RAD = 0.14   # the kit refuses anything above 0.15; stay clear of the edge
DEADBAND_RAD = 0.02
UNWIND_FIRST_RAD = 0.35            # a wrist further than this (20 degrees) from a recorded pose's roll goes there first, alone
DETOUR_M = (0.03, 0.06, 0.10)   # after a contact: back off, go up this far, try the goal again
DETOUR_SIDEWAYS_M = 0.01        # going up gets round something only if the goal is at least this far to the side


def detour_helps(goal, reached, up, start=None) -> bool:
    """After a contact: does going up and trying the goal again get round the thing? Not when the goal is
    straight below where the arm was stopped, or straight below where this pass set out from: coming down
    again meets the same thing. (Both, because fingertips pressed on a table slide: on the bench check they
    ended 4 cm to the side of the goal they had been sent straight down to.)"""
    up = np.asarray(up, float)
    for origin in (reached, start):
        if origin is None:
            continue
        left = np.asarray(goal, float) - np.asarray(origin, float)
        if left @ up < 0 and float(np.linalg.norm(left - (left @ up) * up)) < DETOUR_SIDEWAYS_M:
            return False
    return True
STICTION_RAD = 0.004     # a segment that moves no joint more than this did not move: static friction
SEGMENT_RATE_RAD_S = 0.10  # pace of a joint-space segment; 0.14 rad in 1.4 s, not 4 s
DEADBAND_M = 0.010
# A Cartesian move should cost joint motion of the same order. Well above this and
# the solver has walked to a different arm configuration.
BRANCH_JUMP_RAD_PER_METRE = 40.0


class WatchStop(Exception):
    """Raised by an observer given to Arm.watching(): end this move here. Not a fault: the executor
    holds the arm where it is, as after any move, and the move returns with `watch_stop`."""


def watched_executor(base_class, observer):
    """The executor, showing the observer every cycle's measured joints, command and torque.

    Nothing else changes: the executor's own torque stop, its tracking warning and its hold run as
    they do without it, and they come first on the same reading.
    """
    class WatchedExecutor(base_class):
        def observe(self, command, phase):
            q = super().observe(command, phase)
            row = next((r for r in reversed(self.records) if "q" in r and "torque_Nm" in r), None)
            observer(np.asarray(q, float), np.asarray(command, float),
                     np.asarray(row["torque_Nm"], float) if row else None, phase)
            return q
    return WatchedExecutor


class MotionRefused(RuntimeError):
    """The request was understood and declined, with the reason in the message.

    Every refusal is also recorded for the lab: a pitfall one member keeps hitting
    is one the next member should be told about before they hit it too.
    """

    def __init__(self, message: str = ""):
        super().__init__(message)
        from hub import identity, lessons
        lessons.record(identity.current_member(), "motion refused", message)


def grasp_verdict(arm, measured: float, commanded: float, expect: str | None = None) -> dict:
    """The jaw width where a close stopped, and what it means.

    From the WetLabs benchmark's successful runs (Mecka, 2026; 110 human-graded
    successes, three models): the stop width told the object apart every time —
    ~3 cm a tube cap, ~5 cm the rack wall beside it, ~0 nothing — and agents that
    read it caught wrong grasps before lifting. Compared with the object's catalogued
    width when `expect` names it.
    """
    g = arm.profile.get("gripper", {})
    max_m = float(g.get("max_opening_m", 0.07))
    empty = float(g.get("empty_closed_ratio", 0.0014))
    width_mm = round(max(0.0, measured - empty) * max_m * 1000, 1)
    out = {"jaw_width_mm": width_mm}
    if commanded < 0.2 and measured <= empty + 0.02:
        out["grasp"] = "closed on nothing"
        return out
    if commanded >= measured - 0.01:
        return out                                      # an open, or a stop at the command, says nothing
    if expect:
        try:
            from hub import objects
            dims = (objects.record(expect).get("facts") or {}).get("dims_mm") or {}
            want = dims.get("grasp_width") or dims.get("width") or dims.get("diameter") or dims.get("body_width_approx")
        except KeyError:
            want = None
        if want:
            want = float(want)
            out["expected_width_mm"] = want
            if abs(width_mm - want) <= max(4.0, 0.15 * want):
                out["grasp"] = f"stopped at {expect}'s width: holding it"
            elif width_mm > want:
                out["grasp"] = (f"stopped {width_mm - want:.0f} mm wider than {expect}: something else is between the "
                                f"jaws (a rack wall, a neighbour, two items) — look before lifting")
            else:
                out["grasp"] = f"stopped narrower than {expect}: a partial or tip grasp — look before lifting"
            return out
    out["grasp"] = f"stopped at {width_mm:.0f} mm: holding something that wide"
    return out


class Arm:
    def __new__(cls, name: str, token: str | None = None, host: str = "localhost"):
        # An arm whose profile names another driver (labb's SO-101) answers to the same
        # calls through its own adapter; everything above this line stays the same.
        profile = {a["name"]: a for a in registry.arms()}.get(name, {})
        if profile.get("driver") == "so101":
            from hub.so101 import SO101Arm
            return SO101Arm(name, profile, token)
        return super().__new__(cls)

    def __init__(self, name: str, token: str | None = None, host: str = "localhost"):
        self.name = name
        self.profile = {a["name"]: a for a in registry.arms()}[name]
        if {"workspace_min_m", "workspace_max_m"} & set(self.profile.get("limits", {})):
            raise MotionRefused(f"{name}: the operator removed the workspace box on 2026-10-24 and it "
                                f"must not come back; delete workspace_min_m/workspace_max_m from its profile")
        self.side = self.profile.get("side", "right")
        self.rpc = armclient.connect(name, token=token, host=host)
        from hub.rt.ik_solver import SingleArmIK
        mjcf = str(ROOT / "hub/rt/cone-e-description/robot-welded-base-and-lift.mjcf")
        self.ik = SingleArmIK(mjcf, solver_dt=0.01,
                              joint_names=[f"left_arm_joint{i}" for i in range(1, 7)],
                              ee_frame="left_arm_ee")
        self.ik.init(self.q())
        limits = self.profile.get("limits", {})
        self.torque_limit = np.asarray(limits.get("torque_Nm", [4, 4, 4, 3, 3, 5]), float)
        self.wmin = np.full(3, -np.inf)    # no workspace box; the names stay for old callers
        self.wmax = np.full(3, np.inf)

    # ---- reading -------------------------------------------------------
    def q(self) -> np.ndarray:
        """Measured joint angles, radians, six of them."""
        return np.asarray(getattr(self.rpc, f"get_{self.side}_joint_positions")(), float)

    def torque(self) -> np.ndarray:
        """Measured joint torques, N m; the guard stops a move when these exceed the limits."""
        return np.asarray(getattr(self.rpc, f"get_{self.side}_joint_torque")(), float)

    def ee(self) -> np.ndarray:
        """Flange position in the robot frame, metres (the jaw point is 121 mm further along tool_axis)."""
        pose = getattr(self.rpc, f"get_{self.side}_ee_pose")()
        return np.asarray(pose.translation(), float)

    def gripper(self) -> float:
        """Opening ratio, 0 closed to 1 open; empty-closed reads about 0.0014."""
        return float(getattr(self.rpc, f"get_{self.side}_gripper_exact")())

    def fk(self, q) -> np.ndarray:
        """Flange position for a joint vector, without moving."""
        self.ik.update_configuration(np.asarray(q, float))
        return np.asarray(self.ik.forward_kinematics().translation(), float)

    def state(self) -> dict:
        """One reading of everything: joints, flange, gripper, torque."""
        q, torque, ee = self.q(), self.torque(), self.ee()
        return {"arm": self.name, "q_rad": [round(v, 5) for v in q.tolist()],
                "ee_xyz_m": [round(v, 4) for v in ee.tolist()],
                "gripper_ratio": round(self.gripper(), 4),
                "torque_Nm": [round(v, 3) for v in torque.tolist()],
                "torque_headroom_Nm": round(float(np.min(self.torque_limit - np.abs(torque))), 3)}

    # ---- learned reach ---------------------------------------------------
    def _gain(self, axis: int, positive: bool) -> float:
        """What fraction of a commanded step this direction actually delivers."""
        table = self._learned().get("achieved_fraction") or self.profile.get("achieved_fraction", {})
        return float(table.get(f"{'+' if positive else '-'}{'xyz'[axis]}", 1.0))

    def _learned_path(self) -> Path:
        return ROOT / "state" / "learned" / f"{self.name}.json"

    def _learned(self) -> dict:
        try:
            return json.loads(self._learned_path().read_text())
        except (OSError, ValueError):
            return {}

    def _learn(self, commanded: np.ndarray, achieved: np.ndarray) -> None:
        """Update the direction table so the next first pass lands closer.

        The arm reaches between 91% and 99% of a commanded step depending on
        direction; measuring that once and aiming past it beats discovering it
        again on every move.
        """
        table = dict(self._learned().get("achieved_fraction")
                     or self.profile.get("achieved_fraction", {}))
        for axis in range(3):
            if abs(commanded[axis]) < 0.005:
                continue
            key = f"{'+' if commanded[axis] > 0 else '-'}{'xyz'[axis]}"
            observed = float(np.clip(achieved[axis] / commanded[axis], 0.5, 1.2))
            table[key] = round(0.7 * table.get(key, observed) + 0.3 * observed, 4)
        # Shared measurement, written to state/ where every member may write, not
        # into the arm's committed profile.
        path = self._learned_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"achieved_fraction": table,
                                   "updated_s": time.time()}, indent=2) + "\n")
        os.replace(tmp, path)

    # ---- the guarded primitive ----------------------------------------
    @contextlib.contextmanager
    def attached_payload(self, *, aperture_tolerance=.10):
        """Stop on measured aperture change during a visually verified carry.

        This supplements native motion guards; stable aperture is not grasp proof.
        """
        if getattr(self, '_attachment_guard', None) is not None:
            yield self._attachment_guard       # already inside one: share it
            return
        from hub.attachment_guard import ApertureGuard
        guard=ApertureGuard(self.gripper(),self.profile['gripper']['empty_closed_ratio'],aperture_tolerance)
        self._attachment_guard=guard
        try:
            guard.observe(self.gripper())
            yield guard
            guard.observe(self.gripper())
        finally:
            self._attachment_guard=None

    @contextlib.contextmanager
    def tabletop_contact(self, phase, *, stop_on_contact=False):
        """Monitor arm-load rises during an explicitly authorized contact phase.

        Explicit stop_on_contact stops at the existing sustained load warning,
        without retry; default remains warning-only. Intended for a task whose
        operator explicitly requests stopping on resistance.
        Use check_path(..., allow_table_contact=True) separately for the measured
        support surface. This changes no absolute torque or tracking guard.
        """
        if getattr(self, '_contact_load_guard', None) is not None:
            yield self._contact_load_guard     # already inside one: share it
            return
        from hub.contact_load import LoadRiseGuard
        guard = LoadRiseGuard(self.profile, phase, stop_on_contact=stop_on_contact)
        self._contact_load_guard = guard
        try:
            yield guard
        finally:
            self._contact_load_guard = None

    @contextlib.contextmanager
    def watching(self, observer):
        """Show `observer(q, command, torque, phase)` every cycle (30 Hz) of the moves made inside.

        q are the measured joints, command the joints commanded for that cycle, torque the measured
        joint torques; phase is the executor's ('pre_step', 'step', 'final_settle', ...). An observer
        that raises WatchStop ends the move there: the arm holds where it is and the move returns
        with `watch_stop` (the exception's text). For measuring while moving - where the fingertips
        stopped following (api/contact/touch-height). It adds no guard and removes none.
        """
        previous = getattr(self, '_watcher', None)
        self._watcher = observer
        try:
            yield observer
        finally:
            self._watcher = previous

    @contextlib.contextmanager
    def pressing(self, rise_Nm=None):
        """Moves made inside may press on things: seating a tube, turning a cap, shutting a lid, touching.

        Outside it a move stops early when the joint torques rise by more than free motion makes them
        (hub/rt/firm_contact.py; operator, 2026-12-06: do not hit hard, lightly is fine): it backs off and
        returns `contact` with kind "firm_rise". Inside, that early stop stands aside, or with rise_Nm (one
        number for joints 1-5, or six) waits for that much. The arm's torque limits are the same either way.
        """
        previous = getattr(self, '_pressing', None)
        if rise_Nm is None:
            self._pressing = True
        else:
            rise = np.asarray(rise_Nm, float)
            self._pressing = np.r_[np.full(5, float(rise)), np.inf] if rise.ndim == 0 else rise
        try:
            yield
        finally:
            self._pressing = previous

    def _expected_torque(self):
        """A function q -> what the arm's own weight puts on each joint there, in the units the joints report:
        the model's gravity torque times the scale measured for this arm (profile `torque_model.gravity_scale`,
        admin/site/fit_torque_model.py; joints 1-3 report about a quarter of the model's). None without one."""
        scale = (self.profile.get('torque_model') or {}).get('gravity_scale')
        if not scale:
            return None
        if getattr(self, '_gravity', None) is None:
            import copy
            import mujoco
            model = copy.copy(self.ik.model)          # its own copy: the solver's model keeps its gravity
            data = mujoco.MjData(model)
            names = [model.joint(i).name for i in range(model.njnt)]
            joints = [names.index(f'{self.side}_arm_joint{k}') for k in range(1, 7)]
            mujoco.mj_forward(model, data)
            model.opt.gravity[:] = -9.81 * data.xaxis[joints[0]]    # the arm stands on its joint-1 axis
            self._gravity = (mujoco, model, data, [int(model.jnt_qposadr[j]) for j in joints],
                             [int(model.jnt_dofadr[j]) for j in joints], np.asarray(scale, float))
        mujoco, model, data, q_at, v_at, scale = self._gravity

        def expected(q):
            data.qpos[:] = 0
            data.qvel[:] = 0
            data.qpos[q_at] = np.asarray(q, float)
            mujoco.mj_forward(model, data)
            return scale * data.qfrc_bias[v_at]
        return expected

    def _firm_contact(self):
        """The early stop on a firm contact for the next segment (hub/rt/firm_contact.py), or None where the
        caller presses on purpose or watches the load itself: inside pressing(), watching() and
        tabletop_contact(), and on the way to a recorded pose (home, zero)."""
        from hub.rt.firm_contact import FirmContact
        pressing = getattr(self, '_pressing', None)
        if pressing is True:
            return None
        if pressing is None:
            aside = (getattr(self, '_expect_stall', False) or getattr(self, '_pose_travel', False)
                     or getattr(self, '_watcher', None) is not None
                     or getattr(self, '_contact_load_guard', None) is not None)
            if aside:
                return None
            pressing = (self.profile.get('torque_model') or {}).get('firm_rise_Nm')
        return FirmContact(rise_Nm=pressing, expected=self._expected_torque())

    @contextlib.contextmanager
    def _in_checkout(self):
        """Kept for old callers: the hub's executor needs no working directory."""
        yield

    def _wait_still(self, tolerance_rad: float = 0.0008, timeout_s: float = 6.0) -> bool:
        """Let the arm finish settling before the next segment measures its start.

        The executor rejects a segment whose start pose moves while it takes its
        baseline, and after a segment this arm is still creeping by a millirad or
        two. Waiting is the difference between a clean chain of segments and a
        spurious fault every other move.
        """
        deadline = time.monotonic() + timeout_s
        anchor = self.q()
        stable_since = time.monotonic()
        while time.monotonic() < deadline:
            time.sleep(0.25)
            current = self.q()
            now = time.monotonic()
            if float(np.max(np.abs(current - anchor))) >= tolerance_rad:
                anchor = current
                stable_since = now
            elif now - stable_since >= 1.0:
                return True
        return False

    def _mit_refresh(self):
        """The executor's MIT-mode refresh, sent on this arm's own CAN interface (found by the
        adapter's serial for arms that have one; can_right for the original single-arm setup)."""
        from functools import partial
        from hub.rt.right_joint_motion import refresh_right_mit_mode
        interface = (registry.arm_can(self.profile)["interface"] if self.profile.get("can_serial")
                     else "can_right")
        return partial(refresh_right_mit_mode, interface=interface)

    def _stream(self, target_q: np.ndarray, duration_s: float, *, continuous_joint6_bounds=None, path_validator=None, waypoints=None) -> dict:
        """One segment, through the hub's executor (hub/rt/right_joint_motion.py)."""
        from hub.rt.right_joint_motion import RightJointMotion
        load_guard = getattr(self, '_contact_load_guard', None)
        if load_guard is not None:
            from hub.contact_load import monitored_executor
            RightJointMotion = monitored_executor(RightJointMotion, load_guard)
        attachment_guard=getattr(self,'_attachment_guard',None)
        if attachment_guard is not None:
            from hub.attachment_guard import monitored_executor
            RightJointMotion=monitored_executor(RightJointMotion,attachment_guard,self.gripper)
        watcher = getattr(self, '_watcher', None)
        if watcher is not None:
            RightJointMotion = watched_executor(RightJointMotion, watcher)
        settled = self._wait_still()      # a still arm helps the baseline; not a precondition
        attempts = 1 if continuous_joint6_bounds is not None else 5
        extra = {} if continuous_joint6_bounds is None else dict(
            continuous_joint6_bounds=continuous_joint6_bounds, path_validator=path_validator)
        if waypoints is not None:
            extra['waypoints'] = waypoints
        for attempt in range(attempts):
            log = ROOT / "state" / "motion" / f"{self.name}-{time.time():.3f}"
            start = self.q()
            try:
                with self._in_checkout():
                    executor = RightJointMotion(self.rpc, self._fk_pose, log, refresh=self._mit_refresh())
                    executor.firm = self._firm_contact()
                    executor.execute(start, target_q, duration_s=duration_s, rate_hz=30.0,
                                     motion_kp=MOTION_KP, **extra)
                out = {"log": str(log), "settled_first": settled, "attempt": attempt}
                contact = getattr(executor, "contact", None)
                if contact:                      # the executor stopped once and backed off
                    out["contact"] = contact
                    from hub import identity, lessons
                    lessons.record(identity.current_member(), "contact",
                                   f"{contact.get('kind', 'torque_limit')}: torque "
                                   f"{np.round(contact['torque_at_contact_Nm'], 2).tolist()} Nm; backed off "
                                   f"{contact['backed_off_rad']:.3f} rad", arm=self.name)
                return out
            except WatchStop as stop:                # the observer ended the move; the executor has held the arm
                return {"log": str(log), "settled_first": settled, "attempt": attempt, "watch_stop": str(stop)}
            except RuntimeError as exc:
                exc.motion_log = str(log)
                transient = ("Start pose moved" in str(exc)
                             or "Start-pose guard" in str(exc))
                if not (transient and attempt < attempts-1):
                    if not (getattr(self, "_expect_stall", False) and "No tracking response" in str(exc)):
                        from hub import identity, lessons
                        lessons.record(identity.current_member(), "safety guard tripped",
                                       str(exc), arm=self.name)
                    raise
                # The arm is still creeping: give it a moment and try again from where it is.
                self._wait_still(tolerance_rad=0.0008, timeout_s=10.0)
        raise RuntimeError("unreachable")

    def _fk_pose(self, q):
        self.ik.update_configuration(np.asarray(q, float))
        return self.ik.forward_kinematics()

    def move_joints_to(self, target_q, duration_s: float = 4.0) -> dict:
        """Joint space, chained in trackable segments from measured feedback.

        A segment is paced by its size (SEGMENT_RATE_RAD_S), so a long joint-space
        move does not crawl at the pace of its last millimetre. The loop stops when
        two consecutive segments move no joint more than STICTION_RAD: static
        friction has the last few milliradians and re-commanding them 24 times
        (170 s for a 15 mm descent, 7 min for a hover on 2026-10-16) buys nothing.
        """
        target_q = np.asarray(target_q, float)
        segments, attempted, stuck, contact, watch_stop = [], 0, 0, None, None
        while attempted < 24:
            q = self.q()
            remaining = target_q - q
            if float(np.max(np.abs(remaining))) < 1e-3:
                break
            # Every joint's share of the segment in proportion, so the move keeps to the straight line in joint
            # space. Clipping each joint on its own bent it: the joints with less to do arrived first and the one
            # with most turned alone. arm3 coming home from a carry, 2026-12-10: shoulder and elbow there in two
            # segments, then the wrist turned 2 rad by itself and swept the jaws through the table for 13 more,
            # pushing the tube it had just set down 13 cm (the lowest point 0.9 cm up; on the straight line 8.3).
            step = remaining * min(1.0, MAX_SEGMENT_RAD / float(np.max(np.abs(remaining))))
            if float(np.max(np.abs(step))) < DEADBAND_RAD and segments:
                break                      # the rest is inside the deadband
            seconds = float(np.clip(np.max(np.abs(step)) / SEGMENT_RATE_RAD_S, 1.0, duration_s))
            streamed = self._stream(q + step, seconds)
            achieved = self.q() - q
            segments.append({"commanded_rad": [round(v, 5) for v in step.tolist()],
                             "achieved_rad": [round(v, 5) for v in achieved.tolist()],
                             "seconds": round(seconds, 2)})
            attempted += 1
            if streamed.get("contact"):
                contact = streamed["contact"]
                break                      # pressed on something: stopped and backed off; the caller re-plans
            if streamed.get("watch_stop"):
                watch_stop = streamed["watch_stop"]
                break                      # the caller's observer ended the move here
            stuck = stuck + 1 if float(np.max(np.abs(achieved))) < STICTION_RAD else 0
            if stuck >= 2:
                break                      # static friction holds the rest; it is within tolerance of use
        final = self.q()
        return {"segments": len(segments), "detail": segments,
                "residual_rad": [round(v, 5) for v in (target_q - final).tolist()],
                "q_rad": [round(v, 5) for v in final.tolist()],
                **({"contact": contact} if contact else {}),
                **({"watch_stop": watch_stop} if watch_stop else {})}

    def plan_contact_descent(self, max_descent_m, camera, **options):
        """Preview a bounded contact search; no actuator commands (the unit api/contact/contact_seek)."""
        from hub import apitree
        return apitree.unit_module("contact/contact_seek", "contact_seek").plan_contact_descent(
            self, max_descent_m, camera, **options)

    def descend_until_contact(self, max_descent_m, camera, **options):
        """Stop at a load-change candidate; does not certify table contact (the unit api/contact/contact_seek)."""
        from hub import apitree
        return apitree.unit_module("contact/contact_seek", "contact_seek").descend_until_contact(
            self, max_descent_m, camera, **options)

    def plan_tool_roll(self, angle_deg, camera, **options):
        """Check a mounted-z roll without movement; requires driven joint 6."""
        from hub.tool_roll import plan_tool_roll
        return plan_tool_roll(self, angle_deg, camera, **options)

    def roll_tool(self, angle_deg, camera, **options):
        """Roll while preserving jaw position through the guarded public adapter."""
        from hub.tool_roll import roll_tool
        return roll_tool(self, angle_deg, camera, **options)

    def roll_tool_by(self, angle_deg, camera, **options):
        """Reach a relative tool angle from feedback; return measured progress.

        Example: arm.roll_tool_by(30, camera='side', timeout_s=120).
        Success returns reached/achieved_angle_deg/remaining_angle_deg. A
        failure raises ToolRollRefused with that receipt in .report. Runtime
        capability, geometry and actuator guards remain in force. Internal
        segment timing is not a guarantee of total rotation time.
        """
        from hub.tool_roll import roll_tool_by
        return roll_tool_by(self, angle_deg, camera, **options)

    def maximum_tool_roll(self, direction, **options):
        """Read-only largest signed command goal within runtime and task bounds."""
        from hub.tool_roll import maximum_tool_roll
        return maximum_tool_roll(self, direction, **options)

    def roll_tool_continuous(self, angle_deg, camera, *, duration_s=5., **options):
        """One uninterrupted bounded axial trajectory, with native live guards.

        Duration describes the trajectory; planning/bring-up/settling are extra.
        A limited wrist cannot make an unlimited or out-of-range revolution.
        """
        from hub.continuous_roll import roll_tool_continuous
        return roll_tool_continuous(self, angle_deg, camera, duration_s=duration_s, **options)

    def roll_tool_max(self, direction, camera, **options):
        """Reach maximum permitted signed travel; native guards remain active."""
        from hub.tool_roll import roll_tool_max
        return roll_tool_max(self, direction, camera, **options)

    def move_to(self, xyz, tolerance_m: float = 0.0015, passes: int = 5,
                duration_s: float | None = None, tool_axis=None, solver: str = 'legacy') -> dict:
        """Move the end-effector to xyz (robot frame); see _move_to.

        `tool_axis`: the robot-frame direction the gripper should point (its tool
        axis), e.g. straight down for a top grasp; None keeps the orientation as is.
        This adapter commands pointing and preserves measured joint 6; it does
        not command independent axial roll. That API restriction is not evidence
        of a physical lock. For axial roll, inspect the runtime capability record
        and measured trials, then use the separately gated roll_tool adapter.
        """
        try:
            return self._move_to(xyz, tolerance_m=tolerance_m, passes=passes, duration_s=duration_s,
                                 tool_axis=tool_axis, solver=solver)
        except Exception as exc:                        # noqa: BLE001 - recorded, then re-raised
            self._lease_lost(exc)
            raise

    def tool_axis(self) -> np.ndarray:
        """Where the gripper points now, in the robot frame."""
        from scipy.spatial.transform import Rotation
        pose = getattr(self.rpc, f"get_{self.side}_ee_pose")()
        site = np.asarray(pose.rotation().as_matrix())
        return site @ Rotation.from_euler("xyz", SITE_IN_LINK6).as_matrix().T[:, 2]

    def plan_path(self, waypoints_m, *, tool_axes=None, preserve_rotation=False,
                  level_closing=None, tool_rotations=None) -> dict:
        """Plan current-state Cartesian waypoints with the existing pointing IK.

        Reuse audit 2026-10-24: find_api found check_path, reviewed-vertical-move
        and continuous_roll; none streams multiple Cartesian destinations.
        Reuse solve_position_axis and native execution rather than another
        controller. Interpolation is joint-space between Cartesian waypoints;
        the caller reviews that complete route and the carried object.

        preserve_rotation adds the measured full site rotation as the existing
        IK's objective, using runtime driven joints. Rotation residuals are
        reported, not a new movement gate. Joint-space interpolation does not
        promise constant rotation between knots. Reuse audit 2026-10-25 found
        axis-only carry APIs and plan_jaw_carry's candidate filter, neither a
        full-rotation path objective. This extends the shared solver in place.

        level_closing supplies tool_axis_site, closing_axis_site, normal_robot,
        held_joints and spacing_m as runtime/site inputs. The existing IK keeps
        the closing line in that plane while allowing pointing to vary. spacing_m
        is Cartesian interpolation resolution, not a bound on allowed motion.
        Native execution/contacts remain unchanged; sampled and actual levelness
        still require measurement. No exact physical attitude guarantee is made.

        tool_rotations supplies measured site rotations for registered Cartesian
        references (one 3x3 matrix, or one per waypoint). Reuse audit2026-10-29:
        reach-reviewed-fixture-pose previously retained only the pointing axis;
        use the existing rotation IK objective to include roll, without replaying
        old joint commands. This objective adds no execution guard.
        """
        from hub.pointing import solve_position_axis, level_closing_settings
        points = np.asarray(waypoints_m, float)
        if points.ndim != 2 or points.shape[1] != 3 or not len(points) or not np.isfinite(points).all():
            raise ValueError('Finite Cartesian waypoints required')
        start = self.q()
        requested_points = points.copy()
        rotations = None
        if tool_rotations is not None:
            if preserve_rotation or level_closing is not None or tool_axes is not None:
                raise ValueError('Choose explicit rotations, axes, level closing or preserved rotation')
            rotations = np.broadcast_to(np.asarray(tool_rotations, float),
                                         (len(points), 3, 3)).copy()
            if (not np.isfinite(rotations).all() or
                    not np.allclose(rotations @ rotations.transpose(0, 2, 1), np.eye(3)) or
                    not np.allclose(np.linalg.det(rotations), 1.)):
                raise ValueError('tool_rotations must be proper rotation matrices')
        if level_closing is not None:
            if preserve_rotation:
                raise ValueError('Choose level closing or full rotation')
            level_closing = level_closing_settings(self, level_closing)
            spacing = float(level_closing['spacing_m'])
            if not np.isfinite(spacing) or spacing <= 0:
                raise ValueError('Positive finite Cartesian sampling resolution required')
            previous = np.asarray(self._fk_pose(start).translation())
            if 'point_offset_site_m' in level_closing:
                previous += np.asarray(self._fk_pose(start).rotation().as_matrix()) @ np.asarray(level_closing['point_offset_site_m'])
            sampled = []
            sampled_axes = []
            previous_axis = np.asarray(self.tool_axis(), float)
            previous_axis /= np.linalg.norm(previous_axis)
            requested_axes = (None if tool_axes is None else
                np.broadcast_to(np.asarray(tool_axes, float), points.shape).copy())
            for index, point in enumerate(points):
                count = max(1, int(np.ceil(np.linalg.norm(point-previous)/spacing)))
                if requested_axes is not None:
                    from scipy.spatial import geometric_slerp
                    target_axis = requested_axes[index]
                    target_axis /= np.linalg.norm(target_axis)
                    angle = np.arccos(np.clip(previous_axis @ target_axis, -1., 1.))
                    # Sampling resolution, not a motion limit or refusal gate.
                    axis_spacing = float(level_closing.get('axis_spacing_rad', np.radians(5.)))
                    count = max(count, int(np.ceil(angle/axis_spacing)))
                    sampled_axes.extend(geometric_slerp(previous_axis, target_axis,
                        np.arange(1, count+1)/count))
                    previous_axis = target_axis
                sampled.extend(previous+(point-previous)*i/count for i in range(1, count+1))
                previous = point
            points = np.asarray(sampled)
            if requested_axes is not None:
                tool_axes = np.asarray(sampled_axes)
        if preserve_rotation and tool_axes is not None:
            raise ValueError('Choose current full rotation or explicit tool axes')
        rotation = (np.asarray(self._fk_pose(start).rotation().as_matrix())
                    if preserve_rotation else None)
        # A requested direction is an objective alongside level closing, not a
        # replacement for it. Reuse audit2026-10-28: public_level_closing_path
        # already solves both objectives; expose the existing axis argument.
        axes = (np.tile(self.tool_axis(), (len(points), 1)) if tool_axes is None
                else np.broadcast_to(np.asarray(tool_axes, float), points.shape).copy())
        stages = []
        q = start.copy()
        try:
            for index, (point, axis) in enumerate(zip(points, axes)):
                objective = rotations[index] if rotations is not None else rotation
                options = {} if objective is None else {'rotation': objective}
                if level_closing is not None:
                    options['level_closing'] = level_closing
                plan = solve_position_axis(self, q, point, axis, **options)
                stages.append(dict(goal_m=point.tolist(), tool_axis=axis.tolist(), **plan))
                q = np.asarray(plan['q'])
            return dict(start_q_rad=start.tolist(), waypoints_m=points.tolist(),
                        requested_waypoints_m=requested_points.tolist(),
                        level_closing=level_closing,
                        preserve_rotation=preserve_rotation,
                        target_rotation=(rotations[-1].tolist() if rotations is not None
                                         else None if rotation is None else rotation.tolist()),
                        target_rotations=None if rotations is None else rotations.tolist(),
                        stages=stages, valid=all(p['valid'] for p in stages), motion_commanded=False)
        finally:
            self.ik.update_configuration(start)

    def move_path(self, waypoints_m, *, duration_s, tool_axes=None, preserve_rotation=False,
                  level_closing=None, tool_rotations=None) -> dict:
        """One public Cartesian route, one native bring-up and final settle.

        Contact exits through the existing native backoff and reports the
        partial result; subsequent waypoints are not dispatched again. Existing
        attachment/load wrappers, lease enforcement and stop handling apply.
        Duration is total trajectory time, excluding setup/settling. No automatic
        endpoint correction or waypoint-arrival claim is made.
        """
        if not np.isfinite(duration_s) or duration_s <= 0:
            raise ValueError('Positive finite trajectory duration required')
        started = time.monotonic()
        options = {'preserve_rotation': True} if preserve_rotation else {}
        if level_closing is not None:
            options['level_closing'] = level_closing
        if tool_rotations is not None:
            options['tool_rotations'] = tool_rotations
        plan = self.plan_path(waypoints_m, tool_axes=tool_axes, **options)
        if not plan['valid']:
            raise MotionRefused(f'Cartesian path IK unreachable: {plan}')
        targets = [p['q'] for p in plan['stages']]
        result = dict(plan=plan, requested_duration_s=duration_s, motion_commanded=False)
        try:
            result['motion_commanded'] = True
            result['stream'] = self._stream(np.asarray(targets[-1]), duration_s,
                                           waypoints=targets[:-1])
            result['after'] = self.state()
            if level_closing is not None:
                level_closing = plan['level_closing']
                actual = np.asarray(self._fk_pose(np.asarray(result['after']['q_rad'])).rotation().as_matrix())
                closing = np.asarray(level_closing['closing_axis_site'], float)
                normal = np.asarray(level_closing['normal_robot'], float)
                cosine = (actual @ closing) @ normal / np.linalg.norm(closing) / np.linalg.norm(normal)
                result['closing_tilt_deg'] = float(np.degrees(np.arcsin(np.clip(abs(cosine), 0, 1))))
                if result['stream'].get('log'):
                    from hub.pointing import level_trace
                    try:
                        result['measured_level_trace'] = level_trace(self, result['stream']['log'], level_closing)
                    except Exception as exc:
                        result['level_trace_error'] = str(exc)
            if preserve_rotation or tool_rotations is not None:
                from scipy.spatial.transform import Rotation
                actual = np.asarray(self._fk_pose(np.asarray(result['after']['q_rad'])).rotation().as_matrix())
                result['rotation_error_deg'] = float(np.degrees(Rotation.from_matrix(
                    actual @ np.asarray(plan['target_rotation']).T).magnitude()))
            actual_point = np.asarray(result['after']['ee_xyz_m'], float)
            if level_closing is not None and 'point_offset_site_m' in level_closing:
                actual_point += actual @ np.asarray(level_closing['point_offset_site_m'])
                result['actual_target_point_m'] = actual_point.tolist()
            result['residual_mm'] = float(np.linalg.norm(
                np.asarray(waypoints_m[-1])-actual_point)*1000)
            result['status'] = 'contact' if result['stream'].get('contact') else 'needs_image_review'
            return result
        except BaseException as exc:
            result['error'] = str(exc)
            exc.motion_report = result
            self._lease_lost(exc)
            raise
        finally:
            result['elapsed_s'] = time.monotonic()-started

    def _rotation_pointing(self, axis) -> np.ndarray:
        """A site rotation whose tool axis is `axis`, turned as little as possible from now."""
        from scipy.spatial.transform import Rotation
        axis = np.asarray(axis, float)
        axis /= np.linalg.norm(axis)
        current = self.tool_axis()
        cross = np.cross(current, axis)
        angle = float(np.arctan2(np.linalg.norm(cross), np.dot(current, axis)))
        if angle < 1e-6:
            return np.asarray(getattr(self.rpc, f"get_{self.side}_ee_pose")().rotation().as_matrix())
        turn = Rotation.from_rotvec(cross / np.linalg.norm(cross) * angle).as_matrix()
        return turn @ np.asarray(getattr(self.rpc, f"get_{self.side}_ee_pose")().rotation().as_matrix())

    def _move_to(self, xyz, tolerance_m: float = 0.0015, passes: int = 5,
                duration_s: float | None = None, tool_axis=None, solver: str = 'legacy',
                detours: bool = True) -> dict:
        """Put the end-effector at `xyz` (robot frame, metres), pointing along tool_axis if given.

        A contact on the way (torque over the arm's limit, or a rise free motion does not make:
        hub/rt/firm_contact.py) stops that segment once; the
        executor backs off, and this goes up DETOUR_M[n] along the true vertical and
        tries the goal again — three times, higher each time — before giving up with
        `contacts` in the result. Nobody has to intervene (operator, 2026-10-24). When the goal is
        straight below the contact there is no way round by going up: it stops there and says so
        (2026-12-06: arm1 came down on arm2's gripper again and again).
        """
        goal = np.asarray(xyz, float)
        contacts, gave_up = [], False
        if solver not in ('legacy','position_axis') or (solver == 'position_axis' and tool_axis is None):
            raise ValueError('Choose legacy or position_axis with an explicit tool direction')
        wanted_axis = None if tool_axis is None else np.asarray(tool_axis, float) / np.linalg.norm(tool_axis)
        history = []
        for attempt in range(passes):
            start_q, start_ee = self.q(), self.ee()
            delta = goal - start_ee
            distance = float(np.linalg.norm(delta))
            turn = 0.0 if wanted_axis is None else float(np.degrees(np.arccos(
                np.clip(np.dot(self.tool_axis(), wanted_axis), -1, 1))))
            if distance < tolerance_m and turn < TOOL_AXIS_TOLERANCE_DEG:
                break
            if solver == 'position_axis':
                from hub.pointing import solve_position_axis
                pointing_plan = solve_position_axis(self,start_q,goal,wanted_axis)
                if not pointing_plan['valid']:
                    raise MotionRefused(f'Position-axis goal unreachable: {pointing_plan}')
                solution = np.asarray(pointing_plan['q'],float)
            else:
                import mink
                pose = getattr(self.rpc, f"get_{self.side}_ee_pose")()
                # The legacy path retains its learned overshoot unchanged.
                compensated = start_ee + np.array([
                    delta[i] / max(self._gain(i, delta[i] >= 0), 0.6) for i in range(3)])
                rotation = pose.rotation() if wanted_axis is None else \
                    mink.SO3.from_matrix(self._rotation_pointing(wanted_axis))
                target = mink.SE3.from_rotation_and_translation(rotation, compensated)
                self.ik.update_configuration(start_q)
                solution, _ = self.ik.solve_ik(target, max_iter=10 if wanted_axis is None else 200)
                solution = np.asarray(solution, float)
                solution[5] = start_q[5]  # Non-driven wrist remains measured.
            joint_change = float(np.max(np.abs(solution - start_q)))
            allowed = BRANCH_JUMP_RAD_PER_METRE * max(distance, 1e-3) + np.radians(turn) * 1.5
            if joint_change > allowed:          # a warning, not a refusal (operator, 2026-10-24)
                print(f"[warning] the solver answered this {distance * 1000:.0f} mm move with a "
                      f"{joint_change:.2f} rad joint change (another arm configuration)", flush=True)
            seconds = duration_s if duration_s is not None else \
                float(np.clip(1.2 + distance * 45.0, 1.5, 5.0))
            if wanted_axis is not None:
                seconds = max(seconds, 1.5 + turn / 15.0)
            moved = self.move_joints_to(solution, seconds)
            reached = self.ee()
            residual_mm = round(float(np.linalg.norm(goal - reached)) * 1000, 2)
            history.append({"pass": attempt, "commanded_mm": [round(v * 1000, 1) for v in delta],
                            "achieved_mm": [round(v * 1000, 1) for v in (reached - start_ee)],
                            "residual_mm": residual_mm, "seconds": round(seconds, 2),
                            **({"contact": moved["contact"]} if moved.get("contact") else {})})
            if moved.get("contact"):
                contacts.append({**moved["contact"], "ee_m": [round(v, 4) for v in reached.tolist()]})
                if not detours or len(contacts) > len(DETOUR_M):
                    gave_up = True
                    break                    # three detours did not get round it: stop here, report
                up = np.asarray((self.profile.get("frame") or {}).get("vertical_m", [0, 0, 1]), float)
                up /= np.linalg.norm(up)
                if not detour_helps(goal, reached, up, start_ee):
                    contacts[-1]["no_detour"] = ("the goal is straight below the contact: going up and coming "
                                                 "down again would meet the same thing")
                    gave_up = True
                    break
                height = DETOUR_M[len(contacts) - 1]
                print(f"[contact] detour: up {height * 100:.0f} cm, then the goal again", flush=True)
                detour = self._move_to(reached + up * height, tolerance_m=0.005, passes=2,
                                       tool_axis=tool_axis, solver=solver, detours=False)
                contacts[-1]["detour"] = {"up_m": height, "reached_m": detour["reached_m"],
                                          "blocked": bool(detour.get("contacts"))}
                continue                     # next pass plans the goal from up here
            if attempt == 0 and solver == 'legacy':
                self._learn(delta, reached - start_ee)
            if len(history) > 1 and history[-2]["residual_mm"] - residual_mm < 0.2 \
                    and wanted_axis is None:
                break        # the arm has stopped improving; chasing it only costs time
        final = self.ee()
        out = {"solver": solver, "goal_m": [round(v, 4) for v in goal.tolist()],
               "reached_m": [round(v, 4) for v in final.tolist()],
               "residual_mm": round(float(np.linalg.norm(goal - final)) * 1000, 2),
               "within_tolerance": bool(np.linalg.norm(goal - final) <= tolerance_m),
               "passes": history,
               **({"contacts": contacts, "stopped_by_contact": gave_up} if contacts else {})}
        if wanted_axis is not None:
            axis_now = self.tool_axis()
            out["tool_axis_wanted"] = [round(v, 3) for v in wanted_axis.tolist()]
            out["tool_axis_reached"] = [round(v, 3) for v in axis_now.tolist()]
            out["tool_axis_error_deg"] = round(float(np.degrees(np.arccos(
                np.clip(np.dot(axis_now, wanted_axis), -1, 1)))), 1)
        return out

    def _lease_lost(self, exc: Exception) -> None:
        if "does not hold the lease" in str(exc) or "lease" in str(exc).lower() and "token" in str(exc).lower():
            from hub import identity, lessons
            lessons.record(identity.current_member(), "lease lost mid-task",
                           f"{type(exc).__name__}: {str(exc)[:200]}", arm=self.name)

    def move_by(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, **kw) -> dict:
        """Displace the end-effector by metres in the robot frame (tool_axis=... to also point it)."""
        return self.move_to(self.ee() + np.array([dx, dy, dz], float), **kw)

    def test_lift(self, lift_m: float = 0.02, camera: str | None = None, **kw) -> dict:
        """Lift a little straight up after closing and report what came with it.

        A force-limited close does not prove the right object is held (WetLabs
        benchmark, 2026: ~37 failed runs closed on the rack, the rod stayed behind,
        a lid came with the plate). This lifts lift_m along the true vertical, then
        reports the measured rise, the change in shoulder/elbow torque (a held load
        raises it; a rack coming along raises it a lot) and the gripper width before
        and after (a slip shows as narrowing), with a fresh image when `camera` is
        given. Look at the image before carrying anything.
        """
        up = np.asarray((self.profile.get("frame") or {}).get("vertical_m", [0, 0, 1]), float)
        up /= np.linalg.norm(up)
        g0, tau0, start = self.gripper(), self.torque().copy(), self.ee().copy()
        moved = self.move_to(start + up * lift_m, **kw)
        time.sleep(0.4)
        g1, tau1, end = self.gripper(), self.torque().copy(), self.ee().copy()
        out = {"rose_mm": round(float((end - start) @ up) * 1000, 1), "residual_mm": moved.get("residual_mm"),
               "torque_change_Nm": [round(float(v), 2) for v in (tau1 - tau0)[1:3]],
               "gripper_before": round(g0, 4), "gripper_after": round(g1, 4),
               "slipping": bool(g0 - g1 > 0.03),
               "read_it": "torque up a little: a load is held; up a lot or the rise stalls: something heavy came "
                          "along (the rack, the stack); width narrowing: slipping. The image decides."}
        if camera:
            try:
                from hub import vision
                frame = vision.snapshot(camera)
                out["image_unix_s"] = frame.unix_s
            except Exception:                           # noqa: BLE001
                pass
        return out

    def hop(self, dx: float = 0.0, dy: float = 0.0, dz: float = 0.0, lift_m: float = 0.05,
            **kw) -> dict:
        """Lift clear, translate, come back down: how to move sideways near a surface.

        Sliding while pressing on the table drags whatever is beside the gripper along
        (labowner, 2026-10-10, after a descent landed 10 cm beside the flask). "Up" is
        the arm's true vertical from its profile, not +z.
        """
        up = np.asarray((self.profile.get("frame") or {}).get("vertical_m", [0, 0, 1]), float)
        up /= np.linalg.norm(up)
        start = self.ee().copy()
        raised = self.move_to(start + up * lift_m, **kw)
        across = self.move_to(start + up * lift_m + np.array([dx, dy, dz], float), **kw)
        landed = self.move_to(start + np.array([dx, dy, dz], float), **kw)
        return {"lift": raised["residual_mm"], "translate": across["residual_mm"],
                "descend": landed["residual_mm"], "reached_m": landed["reached_m"],
                "residual_mm": landed["residual_mm"]}

    def down_axis(self) -> np.ndarray:
        """Unit downward direction from this arm's registered vertical; no motion.

        Missing, malformed, or zero vertical is refused rather than assuming -z.
        The profile is the runtime snapshot loaded by this Arm instance.
        """
        try:
            up = np.array(self.profile["frame"]["vertical_m"], dtype=float, copy=True)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError("A finite nonzero frame.vertical_m vector is required") from exc
        if up.shape != (3,) or not np.all(np.isfinite(up)):
            raise ValueError("frame.vertical_m must contain three finite numbers")
        scale = float(np.max(np.abs(up)))
        if scale == 0.0:
            raise ValueError("frame.vertical_m must be nonzero")
        up /= scale
        return -up / np.linalg.norm(up)

    def move_to_down(self, xyz, **kw) -> dict:
        """Move to a flange position in robot-frame metres, pointing straight down.

        Uses move_to's guards, tolerances, feedback and return fields unchanged.
        xyz is the flange target, not the jaw or object position. Check the full
        approach and tool sweep first. This sets pointing, not axial wrist roll;
        inspect tool_axis_error_deg as well as the Cartesian residual.
        """
        if "tool_axis" in kw:
            raise ValueError("move_to_down fixes tool_axis; use move_to for another direction")
        return self.move_to(xyz, tool_axis=self.down_axis(), **kw)

    def point_down(self, **kw) -> dict:
        """Point straight down at the current flange target; the jaws sweep an arc.

        Uses move_to_down with point_tool's default 4 mm flange tolerance.
        Caller options may override that tolerance. Axial roll is separate.
        Inspect free space before turning; this does not hold the jaw point fixed.
        """
        axis = self.down_axis()
        if "tool_axis" in kw:
            raise ValueError("point_down fixes tool_axis; use point_tool for another direction")
        kw.setdefault("tolerance_m", 0.004)
        return self.move_to(self.ee(), tool_axis=axis, **kw)

    def point_tool(self, axis, **kw) -> dict:
        """Turn the gripper to point along `axis` (robot frame) without moving the flange."""
        return self.move_to(self.ee(), tool_axis=axis, tolerance_m=0.004, **kw)

    def move_joint_by(self, joint: int, delta_rad: float, duration_s: float = 4.0) -> dict:
        """One joint, by a signed amount. `joint` is 1-6, as the hardware numbers them."""
        if not 1 <= joint <= 6:
            raise MotionRefused("joints are numbered 1 to 6")
        if abs(delta_rad) < DEADBAND_RAD:
            raise MotionRefused(
                f"{delta_rad:.4f} rad is inside the measured static-friction band "
                f"({DEADBAND_RAD} rad); the joint will not move")
        target = self.q()
        target[joint - 1] += delta_rad
        return self.move_joints_to(target, duration_s)

    # ---- fixed poses and the gripper ------------------------------------
    def _pose_driven_joints(self, label=None):
        """Pose homing may retain an enabled wrist with unqualified zero travel.
        A pose may say otherwise for itself (`home_preserve_joints`): home turns the wrist
        so the jaws close level (2026-11-24, operator: the gripper is basically level)."""
        driven=self.profile.get('driven_joints',list(range(6)))
        preserve=self.profile.get('pose_preserve_joints',[])
        if label and f'{label}_preserve_joints' in self.profile:
            preserve=self.profile[f'{label}_preserve_joints']
        if any(type(i) is not int or i not in driven for i in preserve):
            raise MotionRefused('Invalid pose_preserve_joints registry entry')
        return [i for i in driven if i not in preserve]

    def _drive_to(self, pose: list, duration_s: float, label: str) -> dict:
        """Move the driven joints to a recorded pose; joints outside driven_joints stay where they read."""
        driven = self._pose_driven_joints(label)
        target = self.q().copy()
        for index in driven:
            target[index] = float(pose[index])
        # The way to a recorded pose swings the whole arm, and its own cables load the joints on it (arm3's
        # wrist coming back from pointing down: 1.8 N m on joint 5, every time, 2026-12-06). The early stop
        # on a firm contact is for moves toward things; here it stands aside.
        travelling, self._pose_travel = getattr(self, '_pose_travel', False), True
        # A wrist turned away from where the pose wants it has wound its camera cable round the hand. Folding
        # the arm with the cable wound loads the wrist until it stalls (arm3, 2026-12-07: turned 61 degrees to
        # move a cable off a cap, then parked - joint 5 stopped at -3.0 N m; the operator found the cable
        # tangled). So on the way to zero the wrist goes back first, alone, where the arm stands (in the open,
        # at its working height), and the rest of the arm folds with the cable slack. Not on the way up to
        # home: there the wrist would turn while the hand still lies folded over the base.
        turned_back = None
        try:
            if label == "zero" and 5 in driven and abs(float(target[5]) - float(self.q()[5])) > UNWIND_FIRST_RAD:
                first = self.q().copy()
                turned_back = float(target[5]) - float(first[5])
                first[5] = target[5]
                self.move_joints_to(first, max(2.0, duration_s / 2))
            result = self.move_joints_to(target, duration_s)
        finally:
            self._pose_travel = travelling
        reached = self.q()
        worst = max(abs(float(pose[i]) - reached[i]) for i in driven)
        # The zero is the arm lying on its mechanical stops, and it comes to rest a few hundredths of a
        # radian short of the recorded pose: arm3 parks within 0.049 rad of it every time (2026-12-13,
        # and the same reading to a few thousandths each park). _to_zero already calls that arriving when
        # the joints stop answering (STOPS_RAD), and the hub reads the arm as parked at 0.08 rad
        # elsewhere; a drive that ends there quietly was still saying reached: False, so every park of
        # arm3 read as a failure to whoever asked.
        on_stops = label == "zero" and worst < STOPS_RAD
        result.update({"pose": label, "reached": bool(worst < 0.02 or on_stops),
                       "worst_joint_error_rad": round(worst, 4), "driven_joints": list(driven)})
        if on_stops and worst >= 0.02:
            result["resting_on_stops"] = True
        if turned_back is not None:
            result["wrist_turned_back_first_rad"] = round(turned_back, 3)
        return result

    def go_home(self, duration_s: float = 6.0) -> dict:
        """The working pose every task starts from (home_q_rad)."""
        home = self.profile.get("home_q_rad") or self.profile.get("zero_q_rad")
        if home is None:
            raise MotionRefused(f"{self.name} has no home_q_rad in its profile; measure the pose "
                                f"you want as home and record it there before relying on it")
        return self._drive_to(home, duration_s, "home")

    def joint_ranges(self) -> np.ndarray:
        """Joint ranges (rad), one [low, high] row per joint: the runtime IK model's, narrowed where the
        profile's `reach_rad` ({"6": [low, high]}, joints numbered 1-6) records how far this arm's joint
        really turns. arm1's joint 6 stops at +1.336 rad although the model says +3 (measured 2026-12-03):
        plans that asked for more stalled against the stop with the tube half-turned."""
        m = self.ik.model
        ranges = np.asarray([m.jnt_range[m.dof_jntid[d]] for d in self.ik.dof_ids], float)
        for joint, (low, high) in (self.profile.get("reach_rad") or {}).items():
            i = int(joint) - 1
            ranges[i] = [max(ranges[i][0], float(low)), min(ranges[i][1], float(high))]
        return ranges

    def recover_joint_bounds(self, margin_rad: float = 0.03, max_excess_rad: float = 0.15,
                             duration_s: float = 2.0) -> dict:
        """Bring joints that settled just outside the model's range back inside it.

        A move can settle a hair past a bound under gravity (joint 5 at -1.2159 against
        -1.2 on 2026-10-19), and every planner then refuses to start from there. This
        moves only the offending joints, only inward, to the bound plus margin_rad; the
        others are commanded where they are. One guarded segment through the kit's
        executor (torque and tracking guards unchanged). Any excess is brought back;
        max_excess_rad is kept for old callers and no longer refuses.
        """
        ranges = self.joint_ranges()
        q = self.q()
        driven = self.profile.get("driven_joints", list(range(len(q))))
        target, moved = q.copy(), {}
        for i in driven:
            lo, hi = ranges[i]
            if q[i] < lo or q[i] > hi:
                excess = (lo - q[i]) if q[i] < lo else (q[i] - hi)
                target[i] = lo + margin_rad if q[i] < lo else hi - margin_rad
                moved[i + 1] = {"from_rad": round(float(q[i]), 5), "to_rad": round(float(target[i]), 5),
                                "excess_rad": round(float(excess), 5)}
        if not moved:
            return {"recovered": False, "note": "every driven joint is inside its range; nothing to do"}
        self._stream(target, duration_s)
        self.hold()
        after = self.q()
        inside = all(ranges[i][0] <= after[i] <= ranges[i][1] for i in driven)
        return {"recovered": bool(inside), "joints": moved, "q_after_rad": [round(float(v), 5) for v in after],
                "note": "inside every range now" if inside else "still outside after one segment; look before retrying"}

    def park(self, duration_s: float = 4.0) -> dict:
        """Leave the arm at its zero: folded over the base, resting on its stops.

        This is where an idle arm waits — the end of every replay trial, and the
        pose a session finds it in. Starting work is go_zero (zero, then home).
        """
        return self._to_zero(duration_s)

    def go_zero(self, duration_s: float = 4.0) -> dict:
        """Reset the arm: to its own zero (every driven joint at 0), then to home.

        The zero visit is what clears accumulated joint error, so starting work means
        zero and then home — home being the working pose a task begins from. Every
        reproducibility run starts this way, and so does every new session. An arm
        that is finished with is left at zero (`park`).
        """
        at_zero = self._to_zero(duration_s)
        time.sleep(0.5)
        at_home = self.go_home(duration_s)
        return {"zero": at_zero, "home": at_home, "at_home": at_home["reached"],
                "at_zero": at_home["reached"],            # kept for callers that read the old key
                "worst_joint_error_rad": at_home["worst_joint_error_rad"]}

    def to_zero(self, duration_s: float = 4.0) -> dict:
        """Fold the arm onto its own stops (every driven joint at 0) and hold it there.

        How every session starts (the hub does it when the arm is acquired, 2026-11-24): the
        same pose every time, joint error cleared, and nothing to fall if the arm's server
        stops. Go to the working pose with go_home() (or go_zero(): zero, then home) when a
        task needs it."""
        at_zero = self._to_zero(duration_s)
        return {"zero": at_zero, "at_zero": bool(at_zero.get("reached")),
                "worst_joint_error_rad": at_zero.get("worst_joint_error_rad")}

    def _to_zero(self, duration_s: float) -> dict:
        zero = self.profile.get("zero_q_rad")
        if zero is None:
            raise MotionRefused(f"{self.name} has no zero_q_rad in its profile")
        driven = self._pose_driven_joints()
        # The zero is defined by the arm's mechanical stops: it comes to rest a few
        # hundredths of a radian short of 0 and the joints stop answering commands.
        # That stall, within STOPS_RAD of zero, is the arm arriving, not a fault.
        self._expect_stall = True
        try:
            at_zero = self._drive_to(zero, duration_s, "zero")
        except RuntimeError as exc:
            short = max(abs(float(zero[i]) - self.q()[i]) for i in driven)
            if "No tracking response" not in str(exc) or short > STOPS_RAD:
                raise
            at_zero = {"pose": "zero", "reached": True, "resting_on_stops": True,
                       "worst_joint_error_rad": round(short, 4), "driven_joints": list(driven)}
        finally:
            self._expect_stall = False
        self.hold()
        return at_zero

    def grip_effort(self, effort_mNm: float | None = None) -> int | None:
        """How hard the gripper squeezes, 0-5000 (0.001 N m at its motor); give a number to change it. It stays
        until changed again or the arm's server restarts. The default 1000 holds a tube against lifting; a tube
        that the other arm twists (unscrewing a cap) turned in the fingers until this was 4000 (2026-12-02).
        None when the arm's server predates the setting."""
        name = f"set_{self.side}_gripper_effort" if effort_mNm is not None else f"get_{self.side}_gripper_effort"
        if not self.rpc._is_callable(name):
            return None
        call = getattr(self.rpc, name)
        return call(float(effort_mNm)) if effort_mNm is not None else call()

    def grip(self, ratio: float, settle_s: float = 1.2, *, duration_s: float | None = None,
             expect: str | None = None, effort_mNm: float | None = None) -> dict:
        """0 closed, 1 open; optional timed aperture ramp with guarded settling.

        effort_mNm: squeeze this hard from now on (see grip_effort).

        duration_s controls the command ramp, not a guaranteed hardware travel
        time. settle_s is the subsequent feedback observation budget. `expect`: the
        object you mean to hold (catalogue name); the result then says whether the
        jaws stopped at its width, wider (something else — a rack wall, two items),
        or closed on nothing. Where the jaws stop is the best grasp signal there is.
        """
        if effort_mNm is not None:
            self.grip_effort(effort_mNm)
        self._grip_began = (time.time(), self._gripper_or_none())
        if duration_s is not None:
            from hub.gripper_motion import grip
            out = grip(self, ratio, duration_s=duration_s, settle_s=settle_s)
            measured = float(out.get("measured", self.gripper()))
            self._note_grip(ratio, measured, expect)
            return {**out, **grasp_verdict(self, measured, ratio, expect)}
        ratio = float(np.clip(ratio, 0.0, 1.0))
        load_guard = getattr(self, '_contact_load_guard', None)
        if load_guard is not None:
            for _ in range(30):
                load_guard.add_baseline(self.torque())
                time.sleep(1 / 30)
        q = self.q()
        getattr(self.rpc, f"set_{self.side}_joint_target")(q, gripper_target=ratio,
                                                           preview_time=0.3)
        if load_guard is None:
            time.sleep(settle_s)
        else:
            try:
                deadline = time.monotonic() + settle_s
                while time.monotonic() < deadline:
                    load_guard.observe(self.torque())
                    time.sleep(min(1 / 30, max(0., deadline - time.monotonic())))
            except BaseException:
                try:
                    getattr(self.rpc, f"set_{self.side}_joint_target")(
                        self.q(), gripper_target=self.gripper(), preview_time=.1)
                finally:
                    self.hold()
                raise
        measured = self.gripper()
        empty = self.profile.get("gripper", {}).get("empty_closed_ratio", 0.0014)
        self._note_grip(ratio, measured, expect)
        return {"commanded": ratio, "measured": round(measured, 4),
                "holding_something": bool(ratio < 0.2 and measured > empty + 0.05),
                **grasp_verdict(self, measured, ratio, expect)}

    def _gripper_or_none(self) -> float | None:
        try:
            return float(self.gripper())
        except Exception:                               # noqa: BLE001 - only for the record of the grip
            return None

    def _note_grip(self, commanded, measured, expect) -> None:
        """What the hand holds now, so that a drop shows on the monitor (hub/fallen.py, watched by hub/armd.py), and
        one line for every grip in state/grips.jsonl: when it began and ended, from what opening, what was
        commanded, where the jaws stopped and whether that was on something. The wrist camera's pictures just
        before and after each are the examples a "will this close hold / is it held" classifier learns from
        (operator, 2026-12-08; api/see/held-in-wrist): until then no grip was recorded anywhere."""
        try:
            from hub import fallen
            empty = float(self.profile.get("gripper", {}).get("empty_closed_ratio", 0.0014))
            fallen.note_grip(self.name, float(commanded), float(measured), empty, expect)
        except Exception:                               # noqa: BLE001 - the list of fallen things never stops a grip
            pass
        try:
            began, before = getattr(self, "_grip_began", None) or (None, None)
            empty = float(self.profile.get("gripper", {}).get("empty_closed_ratio", 0.0014))
            row = {"unix_s": round(time.time(), 3), "began_s": began and round(began, 3), "arm": self.name,
                   "from": before if before is None else round(before, 4), "commanded": round(float(commanded), 4),
                   "measured": round(float(measured), 4),
                   "holding": bool(float(commanded) < 0.2 and float(measured) > empty + 0.05), "expect": expect or ""}
            try:
                row["ee"] = [round(float(v), 4) for v in self.ee()]     # where the hand was: on the table or in the air
            except Exception:                           # noqa: BLE001
                pass
            try:
                with GRIPS.open("a") as f:
                    f.write(json.dumps(row) + "\n")
            except OSError:
                # An agent's sandbox (Codex, a local model's scripts) cannot write state/grips.jsonl, only the motion
                # records: on 2026-12-11 no grip of a sandboxed run was written down, and the bench microphone silenced
                # the closes made without a move. The same line goes there, as a record of its own whose first line
                # is the grip's start (what the recorder keeps sound around); grip_rows() reads both.
                note = GRIP_NOTES / f"{self.name}-gripnote-{time.time_ns()}.json"
                note.write_text(json.dumps({"phase": "grip", "unix_s": row["began_s"] or row["unix_s"]}) + "\n"
                                + json.dumps(row) + "\n")
        except Exception:                               # noqa: BLE001 - a record never stops a grip
            pass

    def hold(self) -> dict:
        """Hold here and drop to holding gains."""
        q = self.q()
        getattr(self.rpc, f"set_{self.side}_joint_target")(q, gripper_target=None,
                                                           preview_time=0.2)
        getattr(self.rpc, f"set_{self.side}_gain")(HOLD_KP, HOLD_KD)
        return {"holding_at": [round(v, 5) for v in q.tolist()]}
