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
* **Guards untouched.** Torque limits, tracking stops, workspace clamp and
  keep-outs are the kit's, and this module never relaxes them.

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
sys.path.insert(0, str(ROOT))
from hub import armclient, registry  # noqa: E402

HOLD_KP, HOLD_KD = np.full(6, 2.5), np.full(6, 0.2)
MOTION_KP = np.array([7.0, 8.0, 8.0, 8.0, 9.0, 8.0])
MOTION_KD = np.array([0.4, 0.4, 0.4, 0.3, 0.3, 0.3])
TOOL_AXIS_TOLERANCE_DEG = 2.0
STOPS_RAD = 0.1                          # how far short of 0 the stops hold the arm
SITE_IN_LINK6 = (0.0, -1.57, 0.0)        # the MJCF *_arm_ee site, on link6
MAX_SEGMENT_RAD = 0.14   # the kit refuses anything above 0.15; stay clear of the edge
DEADBAND_RAD = 0.02
STICTION_RAD = 0.004     # a segment that moves no joint more than this did not move: static friction
SEGMENT_RATE_RAD_S = 0.10  # pace of a joint-space segment; 0.14 rad in 1.4 s, not 4 s
DEADBAND_M = 0.010
# A Cartesian move should cost joint motion of the same order. Well above this and
# the solver has walked to a different arm configuration.
BRANCH_JUMP_RAD_PER_METRE = 40.0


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
        self.side = self.profile.get("side", "right")
        self.rpc = armclient.connect(name, token=token, host=host)
        checkout = self.profile["checkout"]
        if checkout not in sys.path:
            sys.path.insert(0, checkout)
        from robot.arm.ik_solver import SingleArmIK
        mjcf = str(Path(checkout) / "robot/cone-e-description/robot-welded-base-and-lift.mjcf")
        self.ik = SingleArmIK(mjcf, solver_dt=0.01,
                              joint_names=[f"left_arm_joint{i}" for i in range(1, 7)],
                              ee_frame="left_arm_ee")
        self.ik.init(self.q())
        limits = self.profile.get("limits", {})
        self.torque_limit = np.asarray(limits.get("torque_Nm", [4, 4, 4, 3, 3, 5]), float)
        self.wmin = np.asarray(limits.get("workspace_min_m", [-9, -9, -9]), float)
        self.wmax = np.asarray(limits.get("workspace_max_m", [9, 9, 9]), float)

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
                "torque_headroom_Nm": round(float(np.min(self.torque_limit - np.abs(torque))), 3),
                "inside_workspace": bool(np.all(ee >= self.wmin) and np.all(ee <= self.wmax))}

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
            raise RuntimeError('Nested attachment monitoring is unsupported')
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
    def tabletop_contact(self, phase):
        """Monitor arm-load rises during an explicitly authorized contact phase.

        Use check_path(..., allow_table_contact=True) separately for the measured
        support surface. This changes no absolute torque or tracking guard.
        """
        if phase not in ('approach', 'align', 'descend', 'close', 'open', 'retreat'):
            raise ValueError('Unknown tabletop contact phase')
        if getattr(self, '_contact_load_guard', None) is not None:
            raise RuntimeError('Nested contact phases are not supported')
        from hub.contact_load import LoadRiseGuard
        guard = LoadRiseGuard(self.profile, phase)
        self._contact_load_guard = guard
        try:
            yield guard
        finally:
            self._contact_load_guard = None

    @contextlib.contextmanager
    def _in_checkout(self):
        """The kit resolves src/configs/safety.json against the working directory."""
        previous = os.getcwd()
        os.chdir(self.profile["checkout"])
        try:
            yield
        finally:
            os.chdir(previous)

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

    def _stream(self, target_q: np.ndarray, duration_s: float) -> dict:
        """One segment, through the kit's guarded executor."""
        from rollout.right_joint_motion import RightJointMotion
        load_guard = getattr(self, '_contact_load_guard', None)
        if load_guard is not None:
            from hub.contact_load import monitored_executor
            RightJointMotion = monitored_executor(RightJointMotion, load_guard)
        attachment_guard=getattr(self,'_attachment_guard',None)
        if attachment_guard is not None:
            from hub.attachment_guard import monitored_executor
            RightJointMotion=monitored_executor(RightJointMotion,attachment_guard,self.gripper)
        settled = self._wait_still()
        if not settled:
            raise MotionRefused('Arm did not remain still for the baseline; no segment dispatched')
        for attempt in range(3):
            log = ROOT / "state" / "motion" / f"{self.name}-{time.time():.3f}"
            start = self.q()
            try:
                with self._in_checkout():
                    RightJointMotion(self.rpc, self._fk_pose, log).execute(
                        start, target_q, duration_s=duration_s, rate_hz=30.0,
                        motion_kp=MOTION_KP)
                return {"log": str(log), "settled_first": settled, "attempt": attempt}
            except RuntimeError as exc:
                transient = ("Start pose moved" in str(exc)
                             or "Start-pose guard" in str(exc))
                if not (transient and attempt < 2):
                    if not (getattr(self, "_expect_stall", False) and "No tracking response" in str(exc)):
                        from hub import identity, lessons
                        lessons.record(identity.current_member(), "safety guard tripped",
                                       str(exc), arm=self.name)
                    raise
                # The arm is still creeping. Wait for two consecutive still reads
                # rather than one, which is what makes the next baseline hold.
                if not self._wait_still(tolerance_rad=0.0008, timeout_s=10.0):
                    raise MotionRefused('Arm did not settle after the start-pose rejection') from exc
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
        segments, attempted, stuck = [], 0, 0
        while attempted < 24:
            q = self.q()
            remaining = target_q - q
            if float(np.max(np.abs(remaining))) < 1e-3:
                break
            step = np.clip(remaining, -MAX_SEGMENT_RAD, MAX_SEGMENT_RAD)
            if float(np.max(np.abs(step))) < DEADBAND_RAD and segments:
                break                      # the rest is inside the deadband
            seconds = float(np.clip(np.max(np.abs(step)) / SEGMENT_RATE_RAD_S, 1.0, duration_s))
            self._stream(q + step, seconds)
            achieved = self.q() - q
            segments.append({"commanded_rad": [round(v, 5) for v in step.tolist()],
                             "achieved_rad": [round(v, 5) for v in achieved.tolist()],
                             "seconds": round(seconds, 2)})
            attempted += 1
            stuck = stuck + 1 if float(np.max(np.abs(achieved))) < STICTION_RAD else 0
            if stuck >= 2:
                break                      # static friction holds the rest; it is within tolerance of use
        final = self.q()
        return {"segments": len(segments), "detail": segments,
                "residual_rad": [round(v, 5) for v in (target_q - final).tolist()],
                "q_rad": [round(v, 5) for v in final.tolist()]}

    def plan_contact_descent(self, max_descent_m, camera, **options):
        """Preview a bounded contact search; no actuator commands."""
        from hub.contact_seek import plan_contact_descent
        return plan_contact_descent(self, max_descent_m, camera, **options)

    def descend_until_contact(self, max_descent_m, camera, **options):
        """Stop at a load-change candidate; does not certify table contact."""
        from hub.contact_seek import descend_until_contact
        return descend_until_contact(self, max_descent_m, camera, **options)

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
                duration_s: float | None = None, tool_axis=None, solver: str = 'legacy') -> dict:
        """Put the end-effector at `xyz` (robot frame, metres), pointing along tool_axis if given."""
        goal = np.asarray(xyz, float)
        if solver not in ('legacy','position_axis') or (solver == 'position_axis' and tool_axis is None):
            raise ValueError('Choose legacy or position_axis with an explicit tool direction')
        wanted_axis = None if tool_axis is None else np.asarray(tool_axis, float) / np.linalg.norm(tool_axis)
        if np.any(goal < self.wmin) or np.any(goal > self.wmax):
            raise MotionRefused(
                f"{goal.tolist()} is outside the workspace box "
                f"{self.wmin.tolist()}..{self.wmax.tolist()}")
        history = []
        for attempt in range(passes):
            start_q, start_ee = self.q(), self.ee()
            delta = goal - start_ee
            distance = float(np.linalg.norm(delta))
            turn = 0.0 if wanted_axis is None else float(np.degrees(np.arccos(
                np.clip(np.dot(self.tool_axis(), wanted_axis), -1, 1))))
            if distance < tolerance_m and turn < TOOL_AXIS_TOLERANCE_DEG:
                break
            if distance < DEADBAND_M and attempt == 0 and turn < TOOL_AXIS_TOLERANCE_DEG:
                raise MotionRefused(
                    f"{distance * 1000:.1f} mm is inside this arm's measured deadband "
                    f"({DEADBAND_M * 1000:.0f} mm); it will not move. Ask for a larger "
                    f"move, or approach the point from further away.")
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
                compensated = np.clip(compensated, self.wmin, self.wmax)
                rotation = pose.rotation() if wanted_axis is None else \
                    mink.SO3.from_matrix(self._rotation_pointing(wanted_axis))
                target = mink.SE3.from_rotation_and_translation(rotation, compensated)
                self.ik.update_configuration(start_q)
                solution, _ = self.ik.solve_ik(target, max_iter=10 if wanted_axis is None else 200)
                solution = np.asarray(solution, float)
                solution[5] = start_q[5]  # Non-driven wrist remains measured.
            joint_change = float(np.max(np.abs(solution - start_q)))
            allowed = BRANCH_JUMP_RAD_PER_METRE * max(distance, 1e-3) + np.radians(turn) * 1.5
            if joint_change > allowed:
                raise MotionRefused(
                    f"the solver answered this {distance * 1000:.0f} mm move with a "
                    f"{joint_change:.2f} rad joint change — that is a different arm "
                    f"configuration, not a small step. Use move_joint_by() for a "
                    f"deliberate reconfiguration, or move in stages.")
            seconds = duration_s if duration_s is not None else \
                float(np.clip(1.2 + distance * 45.0, 1.5, 5.0))
            if wanted_axis is not None:
                seconds = max(seconds, 1.5 + turn / 15.0)
            self.move_joints_to(solution, seconds)
            reached = self.ee()
            residual_mm = round(float(np.linalg.norm(goal - reached)) * 1000, 2)
            history.append({"pass": attempt, "commanded_mm": [round(v * 1000, 1) for v in delta],
                            "achieved_mm": [round(v * 1000, 1) for v in (reached - start_ee)],
                            "residual_mm": residual_mm, "seconds": round(seconds, 2)})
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
               "passes": history}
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
    def _drive_to(self, pose: list, duration_s: float, label: str) -> dict:
        """Move the driven joints to a recorded pose; joints outside driven_joints stay where they read."""
        driven = self.profile.get("driven_joints", list(range(len(pose))))
        target = self.q().copy()
        for index in driven:
            target[index] = float(pose[index])
        result = self.move_joints_to(target, duration_s)
        reached = self.q()
        worst = max(abs(float(pose[i]) - reached[i]) for i in driven)
        result.update({"pose": label, "reached": bool(worst < 0.02),
                       "worst_joint_error_rad": round(worst, 4), "driven_joints": list(driven)})
        return result

    def go_home(self, duration_s: float = 6.0) -> dict:
        """The working pose every task starts from (home_q_rad)."""
        home = self.profile.get("home_q_rad") or self.profile.get("zero_q_rad")
        if home is None:
            raise MotionRefused(f"{self.name} has no home_q_rad in its profile; measure the pose "
                                f"you want as home and record it there before relying on it")
        return self._drive_to(home, duration_s, "home")

    def joint_ranges(self) -> np.ndarray:
        """The runtime IK model's joint ranges (rad), one [low, high] row per joint."""
        m = self.ik.model
        return np.asarray([m.jnt_range[m.dof_jntid[d]] for d in self.ik.dof_ids], float)

    def recover_joint_bounds(self, margin_rad: float = 0.03, max_excess_rad: float = 0.15,
                             duration_s: float = 2.0) -> dict:
        """Bring joints that settled just outside the model's range back inside it.

        A move can settle a hair past a bound under gravity (joint 5 at -1.2159 against
        -1.2 on 2026-10-19), and every planner then refuses to start from there. This
        moves only the offending joints, only inward, to the bound plus margin_rad; the
        others are commanded where they are. One guarded segment through the kit's
        executor (torque, tracking, workspace guards unchanged). Refuses an excess over
        max_excess_rad — that is not settling, it is a model or calibration problem.
        """
        ranges = self.joint_ranges()
        q = self.q()
        driven = self.profile.get("driven_joints", list(range(len(q))))
        target, moved = q.copy(), {}
        for i in driven:
            lo, hi = ranges[i]
            if q[i] < lo or q[i] > hi:
                excess = (lo - q[i]) if q[i] < lo else (q[i] - hi)
                if excess > max_excess_rad:
                    raise MotionRefused(f"joint {i + 1} is {excess:.3f} rad outside its range; more than "
                                        f"{max_excess_rad} rad is not settling — look before moving")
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

    def _to_zero(self, duration_s: float) -> dict:
        zero = self.profile.get("zero_q_rad")
        if zero is None:
            raise MotionRefused(f"{self.name} has no zero_q_rad in its profile")
        driven = self.profile.get("driven_joints", list(range(len(zero))))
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

    def grip(self, ratio: float, settle_s: float = 1.2, *, duration_s: float | None = None,
             expect: str | None = None) -> dict:
        """0 closed, 1 open; optional timed aperture ramp with guarded settling.

        duration_s controls the command ramp, not a guaranteed hardware travel
        time. settle_s is the subsequent feedback observation budget. `expect`: the
        object you mean to hold (catalogue name); the result then says whether the
        jaws stopped at its width, wider (something else — a rack wall, two items),
        or closed on nothing. Where the jaws stop is the best grasp signal there is.
        """
        if duration_s is not None:
            from hub.gripper_motion import grip
            out = grip(self, ratio, duration_s=duration_s, settle_s=settle_s)
            return {**out, **grasp_verdict(self, float(out.get("measured", self.gripper())), ratio, expect)}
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
        return {"commanded": ratio, "measured": round(measured, 4),
                "holding_something": bool(ratio < 0.2 and measured > empty + 0.05),
                **grasp_verdict(self, measured, ratio, expect)}

    def hold(self) -> dict:
        """Hold here and drop to holding gains."""
        q = self.q()
        getattr(self.rpc, f"set_{self.side}_joint_target")(q, gripper_target=None,
                                                           preview_time=0.2)
        getattr(self.rpc, f"set_{self.side}_gain")(HOLD_KP, HOLD_KD)
        return {"holding_at": [round(v, 5) for v in q.tolist()]}
