"""Small primitives the pipette-over-open-vessel rehearsal is built from (2026-12-16, right table of firstbench).

Everything is said in an arm's TABLE frame - (forward, left, height above the table) in metres from the arm's base
axis, `hub.calibrate_tip.TableFrame` - because the hub's robot frame is tilted 45 degrees. Nothing here refuses a
move; every move reads back where the hand really is and says the miss.

What was checked before writing (hub/apis.py "pipette stand hang back", "open the cap of a tube", "move the hand
with the closing line level"): cap/turn-in-place (strokes, used as it is), see/tip-in-cameras (rays, the fingers'
end by differencing, used as it is), move/routes (mark/back, used as it is), hub.motion.Arm.move_path with
tool_rotations (full hand pose). None of them takes a held tool's end as the thing to aim: that is this unit.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("WETROBO_HUB") or next(p for p in HERE.parents if (p / "hub" / "vision.py").is_file()))
for p in (ROOT, ROOT / "api" / "see" / "tip-in-cameras", ROOT / "api" / "cap" / "turn-in-place",
          ROOT / "api" / "cap" / "grip-cap-from-above", ROOT / "api" / "move" / "routes"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

HOLDER = "labowner"
TOKENS = Path(os.environ.get("POV_TOKENS", str(Path.home() / ".cache" / "wetrobo" / "pov_tokens.json")))
FIXED = ["head", "phone5", "realsense"]

# Reading back a move (Hand.go): wait for the hand to stop swinging, then read. A wait, never a refusal: after
# SETTLE_MAX_S it reads whatever the hand is doing and goes on. 2026-12-16 (run01 s53-s60): with the pipette held,
# arm1 read back 0.5 s after each move while the pipette still swung, and chased that swing with more moves.
SETTLE_STILL_MM = 0.5      # two flange reads this close, SETTLE_EVERY_S apart = still
SETTLE_EVERY_S = 0.15
SETTLE_MAX_S = 2.0
# Carry the hand's own measured sag over to its next move (Hand.go): the first move of each go() lands where the
# last one sagged to, so it does not need two or three extra start-stop corrections. Learned only while the
# fingers hold the same width (the same load); forgotten when the width changes by more than this.
SAG_SAME_LOAD_MM = 3.0
SAG_BLEND = 0.5            # new first-move error weight in the running estimate


def jsonable(value):
    return json.loads(json.dumps(value, default=lambda v: v.tolist() if hasattr(v, "tolist") else str(v)))


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


# ---- leases ---------------------------------------------------------------------------------------------------
def _tokens() -> dict:
    try:
        return json.loads(TOKENS.read_text())
    except (OSError, ValueError):
        return {}


def lease(arm_name: str, purpose: str, ttl_s: float = 2400.0):
    """An Arm on our own lease: the kept token renewed, or a new lease taken. The token is kept in a private
    file outside the workspace and never printed."""
    from hub import leases
    from hub.motion import Arm
    kept = _tokens()
    token = kept.get(arm_name)
    try:
        if not token:
            raise RuntimeError("no kept token")
        leases.renew(arm_name, token)
    except Exception:                                       # noqa: BLE001 - no live lease of ours: take one
        token = leases.acquire(arm_name, HOLDER, purpose, ttl_s=ttl_s)["token"]
        kept[arm_name] = token
        TOKENS.parent.mkdir(parents=True, exist_ok=True)
        TOKENS.write_text(json.dumps(kept))
        TOKENS.chmod(0o600)
    return Arm(arm_name, token=token)


def release(arm_name: str) -> bool:
    from hub import leases
    kept = _tokens()
    token = kept.pop(arm_name, None)
    TOKENS.write_text(json.dumps(kept))
    return bool(token) and leases.release(arm_name, token)


# ---- frames of reference ----------------------------------------------------------------------------------------
class Hand:
    """An arm with its table frame and its hand's own axes (tool and closing line), read from the hub."""

    def __init__(self, arm):
        from hub import clearance
        from hub.calibrate_tip import TableFrame
        self.arm, self.name = arm, arm.name
        self.tf = TableFrame(arm)
        self.B = np.c_[self.tf.forward, self.tf.left, self.tf.up]           # table axes as robot-frame columns
        mounted, _ = clearance.link6_pose(arm)
        site = np.asarray(arm._fk_pose(arm.q()).rotation().as_matrix())
        t, c = site.T @ mounted[:, 2], site.T @ mounted[:, 1]
        self.site_axes = np.c_[t, c, np.cross(t, c)]                        # tool, closing, normal in the site frame
        tool = arm.profile["tool"]
        self.jaw_m, self.tip_m = float(tool["jaw_point_link6_m"][2]), float(tool["jaw_tip_link6_m"][2])
        self.widest_m = float(arm.profile.get("gripper", {}).get("max_opening_m", 0.07))

    def robot(self, p_table):
        return self.tf.robot(*np.asarray(p_table, float))

    def table(self, p_robot):
        return self.tf.table(p_robot)

    def vec_robot(self, v_table):
        return self.B @ np.asarray(v_table, float)

    def vec_table(self, v_robot):
        return self.B.T @ np.asarray(v_robot, float)

    def rotation(self, axis_table, closing_table):
        """The hub's site rotation that points the tool along axis and the closing line along closing (table)."""
        a = unit(self.vec_robot(axis_table))
        c = self.vec_robot(closing_table)
        c = unit(c - (c @ a) * a)
        return np.c_[a, c, np.cross(a, c)] @ self.site_axes.T

    def pose(self) -> dict:
        """Where the hand is now, in table terms."""
        from hub import clearance
        arm = self.arm
        mounted, _ = clearance.link6_pose(arm)
        flange = self.table(arm.ee())
        axis, closing = self.vec_table(mounted[:, 2]), self.vec_table(mounted[:, 1])
        return {"flange": flange, "axis": axis, "closing": closing, "jaw": flange + axis * self.jaw_m,
                "tip": flange + axis * self.tip_m, "width_mm": self.width_mm(),
                "tilt_from_down_deg": float(np.degrees(np.arccos(np.clip(-axis[2], -1, 1)))),
                "closing_tilt_deg": float(np.degrees(np.arcsin(np.clip(abs(closing[2]), 0, 1))))}

    def width_mm(self) -> float:
        g = self.arm.profile.get("gripper", {})
        return round(max(0.0, self.arm.gripper() - float(g.get("empty_closed_ratio", 0.0014))) * self.widest_m * 1000, 1)

    def plan(self, point_table, axis_table, closing_table=None, at: str = "flange") -> dict:
        """Can the hand make this pose? Nothing moves. {"axis_error_deg", "position_residual_mm", "valid"}."""
        flange = self._flange(point_table, axis_table, at)
        if closing_table is None:
            got = self.arm.plan_path([self.robot(flange)], tool_axes=[unit(self.vec_robot(axis_table))])
        else:
            got = self.arm.plan_path([self.robot(flange)], tool_rotations=self.rotation(axis_table, closing_table))
        st = got["stages"][-1]
        return {"valid": bool(got.get("valid")), "axis_error_deg": round(float(st.get("axis_error_deg") or 0), 1),
                "rotation_error_deg": st.get("rotation_error_deg"),
                "position_residual_mm": round(float(st.get("position_residual_m") or 0) * 1000, 1),
                "q": [round(float(v), 3) for v in st.get("q", [])]}

    def _flange(self, point_table, axis_table, at):
        back = {"flange": 0.0, "jaw": self.jaw_m, "tip": self.tip_m}[at]
        return np.asarray(point_table, float) - unit(axis_table) * back

    def settled_flange(self, still_mm: float = SETTLE_STILL_MM, every_s: float = SETTLE_EVERY_S,
                       max_s: float = SETTLE_MAX_S) -> tuple[np.ndarray, dict]:
        """The flange (table frame) once the hand has stopped swinging: read every every_s until two reads are
        within still_mm, or max_s has passed (then the last read, said as not still). Never refuses anything.
        Returns (flange, {"waited_s", "still", "last_step_mm"})."""
        t0 = time.time()
        last = self.table(self.arm.ee())
        step = float("inf")
        while True:
            time.sleep(every_s)
            now = self.table(self.arm.ee())
            step = float(np.linalg.norm(now - last)) * 1000.0
            last = now
            if step <= still_mm or time.time() - t0 >= max_s:
                break
        return last, {"waited_s": round(time.time() - t0, 2), "still": bool(step <= still_mm),
                      "last_step_mm": round(step, 2)}

    def learned_sag(self) -> np.ndarray:
        """Where this hand's last first moves ended relative to their goal (m, table frame), when the fingers still
        hold what they held then; zeros otherwise. Measured in this session by go(), never a stored constant."""
        sag = getattr(self, "_sag", None)
        if not sag or abs(self.width_mm() - sag["width_mm"]) > SAG_SAME_LOAD_MM:
            return np.zeros(3)
        return np.asarray(sag["m"], float)

    def remember_sag(self, err_m) -> None:
        """Blend a first move's measured end error (m, table) into the running estimate for the current load."""
        err = np.asarray(err_m, float)
        width = self.width_mm()
        old = getattr(self, "_sag", None)
        if old and abs(width - old["width_mm"]) <= SAG_SAME_LOAD_MM:
            err = (1.0 - SAG_BLEND) * np.asarray(old["m"], float) + SAG_BLEND * err
        self._sag = {"m": err, "width_mm": width}

    def go(self, point_table, axis_table=None, closing_table=None, at: str = "flange", duration_s: float = 4.0,
           close_enough_mm: float = 3.0, tries: int = 2, rise_Nm=None) -> dict:
        """Put the flange / jaw point / fingertips at a table point, the tool along axis_table (None: as it points
        now) and, when closing_table is given, the closing line along it. Reads back where the hand is and goes
        again for what is missing (2026-12-16: a hover can end 1-1.5 cm off). Returns the miss in mm.
        rise_Nm: make the moves inside Arm.pressing(rise_Nm) (one number or six) - the hub's early stop on a firm
        contact then waits for that much torque rise. Right for a hand that carries a weight (the pipette, 12-16).
        NOT a cure for stops in "free air": on 2026-12-16 arm2's stops at joint 4 (0.9-1.0 N m) were real - its
        finger was on arm1's wrist camera, because arm2's real closing line is ~57 deg from the commanded one -
        and raising the rise there pressed on. A stop where nothing should be: look before raising anything.

        Fewer start-stops with a load (2026-12-16, "why is the right hand swaying so much?"): the first move aims
        past the goal by this hand's own sag measured on earlier moves at the same grip width (learned_sag), and
        every read-back waits until the hand has stopped swinging (settled_flange) instead of a fixed 0.5 s, so a
        swing is not chased with another move. run01: arm1 with the pipette ended every first move 8-15 mm low,
        then made 2-3 more moves per pose, each one a start and a stop the pipette swung on."""
        import contextlib
        arm = self.arm
        axis_table = self.pose()["axis"] if axis_table is None else unit(axis_table)
        flange = self._flange(point_table, axis_table, at)
        preload = self.learned_sag()
        goal = flange - preload
        out = {"asked_flange": flange, "moves": [], "preloaded_mm": [round(float(v) * 1000, 1) for v in preload]}
        for n_move in range(tries + 1):
            try:
                with (arm.pressing(rise_Nm) if rise_Nm is not None else contextlib.nullcontext()):
                    if closing_table is None:
                        got = arm.move_to(self.robot(goal), tolerance_m=0.002,
                                          tool_axis=unit(self.vec_robot(axis_table)), duration_s=duration_s)
                    else:
                        got = arm.move_path([self.robot(goal)], duration_s=duration_s,
                                            tool_rotations=self.rotation(axis_table, closing_table))
                note = {k: got.get(k) for k in ("residual_mm", "stopped_by_contact", "contacts", "tool_axis_error_deg",
                                                "valid", "reached") if k in got}
            except Exception as exc:                                    # noqa: BLE001 - said, then read back
                note = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
                if closing_table is not None and not out.get("closing_flipped"):
                    # a closing line has no sign: the same grasp with the fingers swapped is half a turn of the
                    # wrist away, and one of the two is often outside joint 6's reach (arm2: 0.4 to 2.9 rad)
                    closing_table = -np.asarray(closing_table, float)
                    out["closing_flipped"] = note.pop("error")[:80]
                    out["moves"].append(note)
                    continue
            reached, note["settle"] = self.settled_flange()
            miss = (reached - flange) * 1000.0
            note["miss_mm"] = [round(float(v), 1) for v in miss]
            out["moves"].append(note)
            if n_move == 0 and "error" not in note and not (note.get("contacts") or note.get("stopped_by_contact")):
                self.remember_sag(reached - goal)                     # where this load makes a move end, measured
            if float(np.linalg.norm(miss)) <= close_enough_mm or "error" in note:
                break
            if note.get("contacts") or note.get("stopped_by_contact"):
                out["touched"] = True                                  # something is there: say so, do not press on
                break
            goal = goal - miss / 1000.0 * 0.8                            # aim past by what was missed
        now = self.pose()
        out.update(flange=now["flange"], miss_mm=[round(float(v), 1) for v in (now["flange"] - flange) * 1000],
                   axis_error_deg=round(float(np.degrees(np.arccos(np.clip(now["axis"] @ axis_table, -1, 1)))), 1),
                   closing_tilt_deg=round(now["closing_tilt_deg"], 1))
        return jsonable(out)

    def shift(self, by_table_m, duration_s: float = 3.0) -> dict:
        """Move the hand by a table-frame vector, pose kept (full rotation held); reads back what it really did."""
        from hub import clearance
        before = self.pose()
        site = np.asarray(self.arm._fk_pose(self.arm.q()).rotation().as_matrix())
        goal = before["flange"] + np.asarray(by_table_m, float)
        note = {}
        try:
            got = self.arm.move_path([self.robot(goal)], duration_s=duration_s, tool_rotations=site)
            note = {k: got.get(k) for k in ("stopped_by_contact", "contacts") if k in got}
        except Exception as exc:                                        # noqa: BLE001
            note = {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        _, note["settle"] = self.settled_flange()                       # read once the hand stopped swinging
        after = self.pose()
        note.update(asked_mm=[round(float(v) * 1000, 1) for v in by_table_m],
                    went_mm=[round(float(v), 1) for v in (after["flange"] - before["flange"]) * 1000],
                    axis_turned_deg=round(float(np.degrees(np.arccos(np.clip(after["axis"] @ before["axis"], -1, 1)))), 1))
        return jsonable(note)

    def grip_mm(self, width_mm: float, duration_s: float = 1.0, effort_mNm: float | None = None) -> dict:
        """Open or close to a width over about duration_s (closing on things takes about a second, policy 86), as
        a ramp of small steps of Arm.grip - the hub's own timed close (hub.gripper_motion) needs a load record that
        arm2's profile does not have (2026-12-16: "Contact mode requires measured normal-load variation"). Says
        where the jaws stopped; a close that stops wide of what was asked is on something."""
        arm = self.arm
        if effort_mNm is not None:
            arm.grip_effort(effort_mNm)
        goal = float(np.clip(width_mm / 1000.0 / self.widest_m, 0.0, 1.0))
        start = float(arm.gripper())
        steps = max(2, int(round(duration_s / 0.16)))
        got = {}
        for k in range(1, steps + 1):
            got = arm.grip(start + (goal - start) * k / steps, settle_s=0.16 if k < steps else 0.9)
        width = self.width_mm()
        return jsonable({"asked_mm": width_mm, "width_mm": width, "stopped_wide_mm": round(width - width_mm, 1),
                         "holding": bool(width - width_mm > 3.0), "grasp": got.get("grasp")})


# ---- pictures ---------------------------------------------------------------------------------------------------
def pictures(out: Path, tag: str, hands=(), cameras=FIXED) -> dict:
    """Fresh pictures of the fixed cameras and each hand's wrist camera, saved as <tag>-<camera>.jpg. A view that
    did not come is named ("none: why"), never left out."""
    import cv2
    from hub import vision
    out.mkdir(parents=True, exist_ok=True)
    got, since = {}, time.time()
    for hand in hands:
        try:
            import grip_cap
            path = grip_cap.wrist_picture(hand.arm, tag)
            if path:
                target = out / f"{tag}-{hand.name}-wrist.jpg"
                target.write_bytes(Path(path).read_bytes())
                got[f"{hand.name}_wrist"] = str(target)
            else:
                got[f"{hand.name}_wrist"] = "none: no new wrist frame"
        except Exception as exc:                                        # noqa: BLE001
            got[f"{hand.name}_wrist"] = f"none: {type(exc).__name__}: {str(exc)[:120]}"
    for cam in cameras:
        try:
            frame = vision.snapshot(cam)
            deadline = time.time() + 6.0
            while frame.unix_s < since and time.time() < deadline:
                time.sleep(0.2)
                frame = vision.snapshot(cam)
            target = out / f"{tag}-{cam}.jpg"
            cv2.imwrite(str(target), cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2BGR))
            got[cam] = str(target)
        except Exception as exc:                                        # noqa: BLE001
            got[cam] = f"none: {type(exc).__name__}: {str(exc)[:120]}"
    return got


# ---- seeing in the arm's table frame ----------------------------------------------------------------------------
def transform(camera: str, arm_name: str, via: str = "arm1", bridge: str = "head") -> np.ndarray:
    """T_robot_camera for this arm. When this arm's own record of the camera is withdrawn or missing, go through
    an arm that has an accepted one and a camera both arms are calibrated to (phone5 -> arm1 -> head -> arm2)."""
    import tip_in_cameras as tic
    from hub import vision
    try:
        record = json.loads(vision.calibration_path(camera, arm_name).read_text())
        if record.get("accepted") is not False:
            return np.asarray(record["T_robot_camera"], float)
    except (OSError, ValueError, KeyError):
        pass
    return tic.transform(bridge, arm_name) @ np.linalg.inv(tic.transform(bridge, via)) @ tic.transform(camera, via)


def seen_point(hand: Hand, picks: dict, frames: dict | None = None) -> dict:
    """Where the cameras put one thing picked in two pictures: {camera: (u, v)} in the pictures' own pixels ->
    table point of this arm, and how far apart the two rays pass (mm)."""
    import tip_in_cameras as tic
    frames = frames or tic.scene(list(picks))
    rays = [tic.ray(transform(cam, hand.name), frames[cam], px) for cam, px in picks.items()]
    point, gap = tic.meet(rays)
    return {"table": hand.table(point), "ray_gap_mm": round(gap * 1000, 1)}


def project(hand: Hand, camera: str, point_table, frame=None):
    import tip_in_cameras as tic
    from hub import vision
    frame = frame or vision.snapshot(camera)
    return tic.project(transform(camera, hand.name), frame, hand.robot(point_table))


def blue_caps(rgb, min_area: int = 120) -> list:
    """Blue blobs in a picture: [{"centre": (u, v), "box": (x, y, w, h), "area"}], largest first."""
    import cv2
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = ((hsv[..., 0] > 100) & (hsv[..., 0] < 125) & (hsv[..., 1] > 120) & (hsv[..., 2] > 80)).astype(np.uint8)
    n, _, stats, cen = cv2.connectedComponentsWithStats(mask)
    rows = [{"centre": [round(float(v), 1) for v in cen[i]], "box": [int(v) for v in stats[i, :4]],
             "area": int(stats[i, 4])} for i in range(1, n) if stats[i, 4] >= min_area]
    return sorted(rows, key=lambda r: -r["area"])


def unscrew(turner: Hand, holder: Hand | None, cap_mm: float, *, strokes: int = 8, stroke_deg: float = -60.0,
            lift_mm: float = 8.0, effort_mNm: float = 4000, camera: str = "head", out: Path | None = None,
            free_when_holder_rose_below_mm: float = 2.0) -> dict:
    """Turn a gripped screw cap in strokes, in place, until a small lift brings the cap up and leaves the vessel.

    Each stroke: turn the wrist by stroke_deg about the tool (negative = counter-clockwise seen from above =
    opening), then lift lift_mm along the tool and read both hands: the cap is free when the turner rose and the
    holder (whose soft arm follows a vessel still hanging from its thread) did not. Not free: back down the same
    way. When the wrist has no room for the next stroke: open a little wider than the cap, turn back, close slowly
    again, all in place. Counts the degrees the wrist really turned while gripping. Returns {"free", "turned_deg",
    "turns", "strokes": [...]}; the hand ends lifted with the cap when free."""
    import turn_in_place as tip
    arm = turner.arm
    if holder is not None:
        holder.arm.grip_effort(effort_mNm)
    arm.grip_effort(effort_mNm)
    low, high = arm.joint_ranges()[5]
    turned, since_regrip, rows, free = 0.0, 0.0, [], False
    for i in range(strokes):
        q6 = float(arm.q()[5])
        room = np.degrees((q6 - low) if _roll_sign(turner, stroke_deg) < 0 else (high - q6)) - 3.0
        row = {"stroke": i + 1, "joint6_rad": round(q6, 3), "room_deg": round(float(room), 1)}
        if room < abs(stroke_deg) * 0.6:
            opened = turner.grip_mm(min(cap_mm + 10.0, turner.widest_m * 1000), 0.6)
            # turn back as far as the joint has room for (two strokes at most), not only what this call turned:
            # a call that starts with the wrist already at its stop has to rewind too (2026-12-16, six empty strokes)
            other = np.degrees((high - q6) if _roll_sign(turner, stroke_deg) < 0 else (q6 - low)) - 3.0
            back = tip.turn(arm, float(-np.sign(stroke_deg) * min(2 * abs(stroke_deg), max(other, 0.0))), camera)
            closed = turner.grip_mm(0.0, 1.2, effort_mNm)
            row["regrip"] = {"opened_mm": opened["width_mm"], "turned_back_deg": back.get("achieved_deg"),
                             "closed_mm": closed["width_mm"], "holding": closed["holding"]}
            since_regrip = 0.0
            q6 = float(arm.q()[5])
            room = np.degrees((q6 - low) if _roll_sign(turner, stroke_deg) < 0 else (high - q6)) - 3.0
        ask = float(np.sign(stroke_deg) * min(abs(stroke_deg), max(room, 0.0)))
        got = tip.turn(arm, ask, camera)
        did = float(got.get("achieved_deg") or 0.0)
        turned += did
        since_regrip += did
        row.update(asked_deg=ask, achieved_deg=round(did, 1), width_after_turn_mm=turner.width_mm())
        # the lift check, along the tool, both hands read
        h0 = float(holder.pose()["flange"][2]) if holder is not None else None
        t0 = turner.pose()
        with arm.pressing():
            turner.go(np.asarray(t0["flange"]) - np.asarray(t0["axis"]) * lift_mm / 1000.0, t0["axis"], t0["closing"],
                      duration_s=2.0, tries=0)
        time.sleep(0.4)
        t1 = turner.pose()
        rose = float((np.asarray(t1["flange"]) - np.asarray(t0["flange"])) @ (-np.asarray(t0["axis"]))) * 1000
        holder_rose = (float(holder.pose()["flange"][2]) - h0) * 1000 if holder is not None else 0.0
        row.update(lift_rose_mm=round(rose, 1), holder_rose_mm=round(holder_rose, 1), width_lifted_mm=turner.width_mm())
        if out is not None:
            row["pictures"] = pictures(out, f"stroke{i + 1:02d}-lifted", [turner] + ([holder] if holder else []))
        free = rose > 0.6 * lift_mm and abs(holder_rose) < free_when_holder_rose_below_mm and turner.width_mm() > cap_mm - 4
        row["free"] = bool(free)
        rows.append(row)
        print(json.dumps(jsonable(row)), flush=True)
        if free:
            break
        with arm.pressing():
            turner.go(t0["flange"], t0["axis"], t0["closing"], duration_s=2.0, tries=0)
    return {"free": bool(free), "turned_deg": round(turned, 1), "turns": round(abs(turned) / 360.0, 2), "strokes": rows}


def _roll_sign(hand: Hand, angle_deg: float) -> float:
    """Which way joint 6 goes for a roll of this sign about the tool: on these Pipers a positive roll about the
    tool is a positive joint-6 turn (link 6 turns about the tool axis)."""
    return float(np.sign(angle_deg))
