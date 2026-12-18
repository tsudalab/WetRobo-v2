"""Register where each camera is relative to the arm, using the gripper as the marker.

Every plan that moves the arm toward something a camera saw needs the camera-to-arm
transform; without it the kit's skills refuse ("motion_ready" false) and
vision.to_robot refuses. The transform holds for as long as the camera and the arm's
base stay where they are, so it is measured once and redone only when one of them
moves.

No markers are needed. The arm moves its end-effector to a handful of positions
around where it is, translating only — its orientation never changes — and at each
one the arm reports its own position while each camera finds the gripper by its
label (SAM) and measures it with depth. Because the orientation is fixed, the
offset between the gripper's visible centre and the arm's reference point is a
constant, and a rigid fit of the pairs gives the transform with that offset folded
in: vision.to_robot then answers "where must the end-effector go so the gripper is
at this camera point", which is what reaching needs.

A camera's fit is registered only if its residual is small; otherwise it is written
down with the reason and refused, never used.

    python3 hub/calibrate.py --arm arm1            # measure and register
    python3 hub/calibrate.py --arm arm1 --check    # is the registration still right?
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import identity, leases, objects, vision  # noqa: E402

CALIBRATION = ROOT / "site" / "registry" / "calibration"
ACCEPT_RMS_M = 0.015
CHECK_TOLERANCE_M = 0.025
# The depth-vs-mesh residual has a floor of 3-4 cm on this gripper (mesh detail,
# finger opening, depth noise): it does not see a 2 cm drift, it does see a knocked
# camera (a 5 cm shift reads as 50 cm, the background). The tolerance says so.
DEPTH_TOLERANCE_M = 0.08
MAX_CHECK_TURN_DEG = 8.0
OFFSETS_M = [(0.04, 0, 0), (-0.04, 0, 0), (0, 0.04, 0), (0, -0.04, 0), (0, 0, 0.04),
             (0, 0, -0.04), (0.03, 0.03, 0), (-0.03, 0, 0.03), (0, -0.03, 0.03),
             (0.03, -0.03, -0.03), (0.06, 0, 0), (-0.06, 0, 0.02), (0, 0.06, 0), (0, 0, 0.06),
             (0.04, 0.04, 0.04)]   # fifteen: a wider spread pins the rotation better, and outliers cost less


def _take_arm(arm_name: str, purpose: str, ttl_s: float) -> tuple[str, bool]:
    """The caller's own lease if they hold one, else a fresh one. Returns (token, ours)."""
    mine = identity.load_token(arm_name)
    if mine:
        try:
            leases.renew(arm_name, mine)
            return mine, False
        except Exception:                               # noqa: BLE001 - stale token: take a new lease
            pass
    lease = leases.acquire(arm_name, identity.current_member() or "calibration", purpose, ttl_s)
    identity.save_token(arm_name, lease["token"])
    return lease["token"], True


def _give_back(arm_name: str, token: str, ours: bool) -> None:
    if ours:
        leases.release(arm_name, token)
        identity.forget_token(arm_name)


def _leave(arm, start, ours: bool) -> None:
    """After the poses: back to where they started, and - when the run took the arm itself, so nobody is going on
    with it - folded at its zero, where an idle arm waits. A caller working under its own lease gets the arm back
    at the start pose, held.

    2026-12-16: the watcher's own recalibrations (03:46, 04:16, 09:55, 10:24) each ended "needs_marks" and left
    arm4 and arm1 stretched over their tables with no lease for hours: the run went back to its start (home, or
    wherever the last pose left it when that move failed), held and gave the lease back."""
    try:
        arm.move_to(start)
    except Exception:                                   # noqa: BLE001
        pass
    if ours:
        try:
            arm.to_zero()
            return
        except Exception:                               # noqa: BLE001 - a fold that fails still ends held
            pass
    try:
        arm.hold()
    except Exception:                                   # noqa: BLE001
        pass


def configured_cameras() -> list[str]:
    from hub import registry
    return [c["name"] for c in registry.DEVICES["cameras"].values()]


TABLE_TILT_LIMIT_DEG = 5.0        # table normal vs the arm's joint-1 axis; the depth plane and the table tag disagree by ~3 deg, a 12 deg error is what this catches


def independent_checks(camera: str, transform=None, frame=None) -> dict:
    """Is a camera transform physically right? Two readings that owe nothing to the
    calibration being checked:

      * the table's normal, seen by the camera (its depth plane), must be the arm's own
        vertical — its joint-1 axis, because the base sits flat on the table.

    A calibration that agrees with its own fit but fails this is rotated: that is how a
    12 degree tilt lived in the side camera's record from 10-13 to 10-16.
    """
    from hub.motion import Arm
    frame = frame or vision.snapshot(camera)
    if transform is None:
        transform = np.asarray(json.loads((CALIBRATION / f"{camera}.json").read_text())["T_robot_camera"], float)
    R = np.asarray(transform, float)[:3, :3]
    vertical = arm_vertical(Arm("arm1"))
    out = {"camera": camera}
    n_cam = None
    try:
        n_cam = np.asarray(vision.table_plane(frame)["normal"], float)
        out["table_normal_from"] = "depth plane"
    except Exception:                                   # noqa: BLE001
        pass
    if n_cam is not None:
        tilt = float(np.degrees(np.arccos(np.clip(abs((R @ n_cam) @ vertical), 0, 1))))
        out["table_vs_vertical_deg"] = round(tilt, 2)
        out["table_ok"] = tilt <= TABLE_TILT_LIMIT_DEG
    readings = [v for k, v in out.items() if k.endswith("_ok")]
    out["pass"] = bool(readings) and all(readings)
    if not readings:
        out["reason"] = "no table plane in view; nothing to check against"
    return out


def records(camera: str) -> list[Path]:
    """Every accepted-or-not record of a camera: <camera>.json and one <camera>.<arm>.json per further arm."""
    return sorted(set(vision.calibrated_arms(camera).values()))


def register_for_arm(camera: str, arm_name: str, record: dict, by: str, note: str = "", source: str = "") -> dict:
    """Record a passing calibration of `camera` against `arm_name`, in the name of the person who allowed it.

    Always written to <camera>.<arm>.json. It is also the camera's own record (<camera>.json, which everything
    that does not name an arm reads) when that one is for the same arm, is not accepted, or is missing; the record
    it replaces is kept under history/. A camera can so serve two arms (side and front see arm3 and arm4), and
    the first arm's record is not silently replaced by a second arm's."""
    from hub import notes
    CALIBRATION.mkdir(parents=True, exist_ok=True)
    record = {**record, "camera": camera, "arm": arm_name, "accepted": True, "pending": False, "reason": None,
              "passed_automatic_checks": True, "proposed_by": source or record.get("proposed_by"),
              "approved_by": by, "approved": time.strftime("%Y-%m-%d %H:%M"), "approved_s": time.time(),
              "approval_note": note}
    written = []
    first = CALIBRATION / f"{camera}.json"
    old = json.loads(first.read_text()) if first.is_file() else None
    targets = [CALIBRATION / f"{camera}.{arm_name}.json"]
    if old is None or not old.get("accepted") or (old.get("arm") or "arm1") == arm_name:
        targets.append(first)
    for path in targets:
        if path.is_file():
            keep = CALIBRATION / "history" / f"{path.stem}.{time.strftime('%Y%m%d-%H%M%S')}.json"
            keep.parent.mkdir(parents=True, exist_ok=True)
            keep.write_text(path.read_text())
        path.write_text(json.dumps(record, indent=1) + "\n")
        written.append(str(path.relative_to(ROOT)))
    (STATE_DIR / f"physical_strikes_{camera}.json").unlink(missing_ok=True)
    checks = record.get("independent_checks") or {}
    summary = (f"{camera} calibrated against {arm_name} and recorded ({record.get('proposed_by')}; allowed by {by}): "
               f"rms {record.get('rms_m')} m over {record.get('inliers')} poses, table "
               f"{checks.get('table_vs_vertical_deg')} deg; files {written}")
    try:
        notes.post("calibration", "[calibration] " + summary)
    except Exception:                                   # noqa: BLE001
        pass
    return {"accepted": True, "camera": camera, "arm": arm_name, "written": written, "summary": summary}


def pending_path(camera: str) -> Path:
    return CALIBRATION / f"{camera}.pending.json"


PERMISSION_STATE = ROOT / "state" / "calibration_permission.json"


def _permissions() -> dict:
    try:
        return json.loads(PERMISSION_STATE.read_text())
    except (OSError, ValueError):
        return {}


def _save_permissions(state: dict) -> None:
    PERMISSION_STATE.parent.mkdir(parents=True, exist_ok=True)
    PERMISSION_STATE.write_text(json.dumps(state, indent=1) + "\n")


def arm_of(camera: str) -> str | None:
    """The arm this camera's own record was fitted against, if it has one.

    `side` and `front` see arm3 and arm4; `head` and `phone5` see arm1 and arm2. Anything that takes an arm
    on a camera's behalf has to ask this rather than assume (2026-12-14)."""
    path = CALIBRATION / f"{camera}.json"
    if not path.is_file():
        return None
    try:
        return (json.loads(path.read_text()) or {}).get("arm")
    except (OSError, ValueError):
        return None


def permission(camera: str) -> dict:
    """Where the camera stands with the people: {} (nothing asked), asked, or granted_by."""
    return _permissions().get(camera) or {}


def ask_permission(camera: str, why: str, arm_name: str = "arm1", candidate: str | None = None) -> dict:
    """Before a camera is calibrated, a person is asked; nothing moves until they say yes.

    Asked once (one directive, one note); the question stands until a person allows or
    declines it. 2026-10-24, the operator: ask before starting, not for approval at the
    end — the run that follows a yes is the record, in that person's name.
    """
    from hub import directives, notes
    state = _permissions()
    mine = state.get(camera) or {}
    if mine.get("granted_by") or mine.get("asked_s"):
        if candidate and candidate != mine.get("candidate"):
            mine["candidate"] = candidate
            state[camera] = mine
            _save_permissions(state)
        return mine
    text = (f"camera {camera} needs calibrating: {why[:220]}. May the hub calibrate it? "
            + (f"A passing result is already on file ({Path(candidate).name}); a yes records it without moving. "
               if candidate else
               f"It moves {arm_name} through the calibration poses (zero, home, the offsets around home) once the "
               f"bench is free and lit, and the passing result is the record. ")
            + f"Allow with python3 hub/calibrate.py --allow {camera} (or allow_calibration, a person's decision); "
            f"decline with --decline {camera}.")
    mine = {"why": why, "asked": time.strftime("%Y-%m-%d %H:%M"), "asked_s": time.time(), "arm": arm_name}
    if candidate:
        mine["candidate"] = candidate
    try:
        mine["directive_id"] = directives.post("calibration", text)["id"]
        notes.post("calibration", "[calibration] " + text)
    except Exception:                                   # noqa: BLE001
        pass
    state[camera] = mine
    _save_permissions(state)
    return mine


def allow(camera: str, by: str, note: str = "", use_candidate: bool = True) -> dict:
    """A person allows calibrating a camera: the next passing run is the record, in their
    name. A passing candidate the question was asked about is recorded at once."""
    from hub import directives, notes
    state = _permissions()
    mine = state.get(camera) or {}
    if mine.get("directive_id"):
        directives.retire(mine.pop("directive_id"))
    mine.update(granted_by=by, granted=time.strftime("%Y-%m-%d %H:%M"), granted_s=time.time(), note=note)
    state[camera] = mine
    _save_permissions(state)
    # The watcher's retry clock starts again: the person said now, not in six hours.
    if RECALIBRATE_STATE.is_file():
        flagged = json.loads(RECALIBRATE_STATE.read_text())
        if camera in flagged and flagged[camera].pop("last_attempt_s", None) is not None:
            RECALIBRATE_STATE.write_text(json.dumps(flagged, indent=1) + "\n")
    notes.post(by, f"[calibration] {by} allowed calibrating {camera}" + (f": {note}" if note else ""))
    out = {"allowed": camera, "by": by}
    candidate = mine.get("candidate")
    if use_candidate and candidate and Path(candidate).is_file():
        record = json.loads(Path(candidate).read_text())
        if record.get("passed_automatic_checks"):
            out["recorded"] = _accept_permitted(camera, record, record.get("proposed_by") or "candidate", mine)
    return out


def decline(camera: str, by: str, note: str = "") -> dict:
    """A person declines: the question is withdrawn and the watcher stops asking."""
    from hub import directives, notes
    state = _permissions()
    mine = state.pop(camera, None) or {}
    if mine.get("directive_id"):
        directives.retire(mine["directive_id"])
    _save_permissions(state)
    if RECALIBRATE_STATE.is_file():
        flagged = json.loads(RECALIBRATE_STATE.read_text())
        if flagged.pop(camera, None) is not None:
            RECALIBRATE_STATE.write_text(json.dumps(flagged, indent=1) + "\n")
    notes.post(by, f"[calibration] {by} declined calibrating {camera}" + (f": {note}" if note else ""))
    return {"declined": camera, "by": by}


def _overlay(arm, camera: str, record_path: Path, name: str) -> Path | None:
    """The gripper model through the record's transform on the live image, for a person to look at."""
    from PIL import Image
    from hub import clearance
    image = clearance.overlay(arm, camera, (0,), record_path=record_path)
    picture = CALIBRATION / f"{camera}.{name}.jpg"
    Image.fromarray(image).save(picture, quality=88)
    return picture


def _accept_permitted(camera: str, record: dict, source: str, grant: dict, arm=None) -> dict:
    """A person said yes before the run: the passing result is the record, in their name."""
    from hub import notes
    CALIBRATION.mkdir(parents=True, exist_ok=True)
    record = {**record, "camera": camera, "accepted": True, "pending": False, "reason": None, "proposed_by": source,
              "approved_by": grant["granted_by"], "approved": time.strftime("%Y-%m-%d %H:%M"),
              "approved_s": time.time(),
              "approval_note": f"allowed before the run ({grant.get('granted')})"
                               + (f": {grant['note']}" if grant.get("note") else ""),
              "permitted": {k: grant.get(k) for k in ("why", "asked", "granted", "granted_by", "note")}}
    record.pop("candidate_reason", None)
    path = CALIBRATION / f"{camera}.json"
    path.write_text(json.dumps(record, indent=1) + "\n")
    pending_path(camera).unlink(missing_ok=True)
    picture = None
    if arm is not None:
        try:
            picture = _overlay(arm, camera, path, "recorded")
            record["overlay"] = str(picture)
            path.write_text(json.dumps(record, indent=1) + "\n")
        except Exception as exc:                        # noqa: BLE001 - the numbers still go to the people
            record["overlay_error"] = str(exc)[:120]
    state = _permissions()
    state.pop(camera, None)
    _save_permissions(state)
    checks = record.get("independent_checks") or {}
    summary = (f"{camera} calibrated and recorded ({source}; allowed beforehand by {grant['granted_by']}): rms "
               f"{record.get('rms_m')} m, table {checks.get('table_vs_vertical_deg')} deg"
               + (f"; overlay {picture}" if picture else ""))
    try:
        notes.post("calibration", "[calibration] " + summary)
    except Exception:                                   # noqa: BLE001
        pass
    return {"accepted": True, "camera": camera, "source": source, "approved_by": grant["granted_by"],
            "path": str(path), "overlay": str(picture) if picture else None, "summary": summary}


def propose(camera: str, record: dict, source: str, arm=None) -> dict:
    """A calibration that passed every automatic check: the record if a person allowed the
    calibration beforehand, else a candidate — and the person is asked.

    Nothing writes an accepted record on its own say-so (2026-10-18, the operator's
    decision, after a week in which an unapproved record was rotated 12 degrees and
    another was 49 mm short). Since 2026-10-24 the person is asked before the
    calibration starts, not for approval at its end (the operator: "ask whether it may be done
    before calibrating starts, not for approval when it ends"): the run that follows their yes
    is the record, in their name. A passing result nobody was asked about is kept as a
    candidate and the question is asked; a yes records that candidate.
    """
    record = {**record, "camera": camera, "passed_automatic_checks": True, "proposed_by": source,
              "proposed": time.strftime("%Y-%m-%d %H:%M"), "proposed_s": time.time()}
    grant = permission(camera)
    if grant.get("granted_by"):
        return _accept_permitted(camera, record, source, grant, arm)
    path = write_candidate(camera, record, "passed the checks; nobody allowed calibrating beforehand", source="passing")
    if arm is not None:
        try:
            record["overlay"] = str(_overlay(arm, camera, path, "candidate"))
            path.write_text(json.dumps({**record, "accepted": False,
                                        "candidate_reason": "passed the checks; nobody allowed calibrating beforehand"},
                                       indent=1) + "\n")
        except Exception as exc:                        # noqa: BLE001
            record["overlay_error"] = str(exc)[:120]
    asked = ask_permission(camera, f"{source} passed the checks (rms {record.get('rms_m')} m) but nobody was asked "
                                   f"beforehand", candidate=str(path))
    summary = (f"{camera}: passing calibration ({source}) kept as a candidate; a person is asked "
               f"(python3 hub/calibrate.py --allow {camera} records it)")
    return {"accepted": False, "asked": asked.get("asked"), "camera": camera, "source": source,
            "candidate": str(path), "overlay": record.get("overlay"), "summary": summary}


def approve(camera: str, by: str, note: str = "") -> dict:
    """A person approved the pending calibration: it becomes the record."""
    from hub import directives, notes
    path = pending_path(camera)
    if not path.is_file():
        raise FileNotFoundError(f"no pending calibration for {camera}")
    record = json.loads(path.read_text())
    record.update(accepted=True, pending=False, reason=None, approved_by=by,
                  approved=time.strftime("%Y-%m-%d %H:%M"), approved_s=time.time(), approval_note=note)
    (CALIBRATION / f"{camera}.json").write_text(json.dumps(record, indent=1) + "\n")
    path.unlink()
    if record.get("directive_id"):
        directives.retire(record["directive_id"])
    notes.post(by, f"[calibration] {camera} approved by {by} ({record.get('proposed_by')})")
    return {"approved": camera, "by": by}


def reject(camera: str, by: str, note: str = "") -> dict:
    from hub import directives, notes
    path = pending_path(camera)
    if not path.is_file():
        raise FileNotFoundError(f"no pending calibration for {camera}")
    record = json.loads(path.read_text())
    if record.get("directive_id"):
        directives.retire(record["directive_id"])
    write_candidate(camera, {**record, "rejected_by": by, "rejection_note": note}, f"rejected by {by}: {note}",
                    source="rejected")
    path.unlink()
    notes.post(by, f"[calibration] pending {camera} calibration rejected by {by}: {note}")
    return {"rejected": camera, "by": by}


STATE_DIR = ROOT / "state"


def robust_checks(camera: str, frames: int = 7, transform=None) -> dict:
    """independent_checks over several frames, each angle the median of the frames that saw
    its tag; a tag seen in fewer than three frames (half hidden, glancing) does not count."""
    readings = []
    for _ in range(frames):
        try:
            readings.append(independent_checks(camera, transform))
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(0.3)
    out = {"camera": camera, "frames": len(readings)}
    for key, ok_key, test in (("table_vs_vertical_deg", "table_ok", lambda v: v <= TABLE_TILT_LIMIT_DEG),):
        values = [r[key] for r in readings if r.get(key) is not None]
        if len(values) >= 3:
            out[key] = round(float(np.median(values)), 2)
            out[ok_key] = bool(test(out[key]))
            out[key + "_frames"] = len(values)
    oks = [v for k, v in out.items() if k.endswith("_ok")]
    out["pass"] = bool(oks) and all(oks)
    if not oks:
        out["reason"] = "no reference seen in three frames; nothing to judge by"
    return out


def write_candidate(camera: str, record: dict, why: str, source: str = "") -> Path:
    """A transform that did not earn the accepted record is kept beside it, never in it.
    Named by its source, so one source's candidate does not erase another's samples."""
    CALIBRATION.mkdir(parents=True, exist_ok=True)
    source = source or "measured"
    path = CALIBRATION / f"{camera}.candidate.{source}.json"
    record = {**record, "accepted": False, "candidate_reason": why}
    path.write_text(json.dumps(record, indent=1) + "\n")
    return path


DARK_BELOW = 60                   # the scheduler's night threshold, mean RGB over the frame


def bench_brightness(camera: str) -> float:
    try:
        return float(vision.snapshot(camera).rgb.mean())
    except Exception:                                   # noqa: BLE001
        return 0.0


def when_light(arm_name: str, cameras: list[str], poll_s: float = 300.0) -> dict:
    """Wait for daylight and a free arm, then calibrate and post what happened. For a bench nobody is
    standing at."""
    from hub import leases
    while True:
        bright = all(bench_brightness(c) >= DARK_BELOW for c in cameras)
        free = leases.active(leases.connect(), arm_name) is None
        if bright and free:
            report = calibrate(arm_name, cameras)
            return {"report": report, "note": "a passing run is the record when a person allowed the calibration "
                                              "beforehand (--allow); otherwise it is a candidate and they are asked"}
        print(json.dumps({"waiting": {"bright": bright, "arm_free": free}, "unix_s": round(time.time())}), flush=True)
        time.sleep(poll_s)


MARKER_ALONG_MIN_M = 0.04         # the gripper lies further along the tool axis from the wrist than this; the wrist does not


def _gripper_predicted_cam(arm, camera: str) -> tuple[np.ndarray, np.ndarray] | None:
    """The wrist (link6 origin) and the jaw point in the camera frame, through the best
    transform on file (accepted, else the latest candidate). The transform may be off
    by centimetres and degrees; what is used is the direction from wrist to jaw, which
    tells the gripper from the wrist however wrong the translation is."""
    from hub import clearance
    for name in (f"{camera}.json", f"{camera}.candidate.measured.json", f"{camera}.candidate.tags.json",
                 f"{camera}.candidate.json"):
        path = CALIBRATION / name
        if path.is_file():
            try:
                record = json.loads(path.read_text())
                # A failed fit must not steer the next run: its prediction rejected the
                # real gripper and kept the wrong part, run after run (2026-10-21).
                if not record.get("accepted") and float(record.get("rms_m", 1.0)) > PREDICTION_MAX_RMS_M:
                    continue
                T = np.asarray(record["T_robot_camera"], float)
                break
            except (KeyError, ValueError, TypeError):
                continue
    else:
        return None
    r6, origin = clearance.link6_pose(arm)
    jaw = origin + r6 @ clearance.JAW_POINT_LINK6
    Tcr = np.linalg.inv(T)
    return Tcr[:3, :3] @ origin + Tcr[:3, 3], Tcr[:3, :3] @ jaw + Tcr[:3, 3]


PREDICTION_MAX_RMS_M = 0.02      # a candidate fit worse than this is not used to predict the gripper
HOME_HINT_MAX_PX = 90             # the home detection must lie this close to the person-marked gripper pixel
NEAR_HOME_MARGIN_M = 0.04         # a pose's detection may be at most |offset| + this from the home detection
MARKER_FRAMES = 5                 # frames per pose; the median of those that agree is the measurement
MARKER_AGREE_M = 0.03             # frames whose centre is further than this from the median are dropped


NEAR_CLUSTER_M = 0.10             # the gripper is this deep; the mask's background is further behind
NEAR_CLUSTER_MIN_PX = 40
NEAR_CLUSTER_MAX_LATERAL_M = 0.22   # wider than the gripper: the mask took the wrist or the arm


def _near_cluster_centre(frame, mask_rgb) -> dict | None:
    """The gripper's centre from the near cluster of depth inside its mask.

    The label finder's mask swallows background now and then (a mask 0.25 m wide
    with depth spread over 0.5 m, 2026-10-17 09:50), and the median of everything
    inside it then wanders by tens of centimetres. The gripper is the nearest thing
    in its own mask: the points within NEAR_CLUSTER_M of the nearest tenth are it,
    whatever else the mask caught, and their median is a stable centre.
    """
    if mask_rgb is None:
        return None
    mask = vision._mask_to_depth(frame, mask_rgb) & vision.valid_depth(frame.depth)
    rows, cols = np.nonzero(mask)
    if rows.size < NEAR_CLUSTER_MIN_PX:
        return None
    pts = vision.backproject(frame, rows, cols)
    near = pts[:, 2] <= np.percentile(pts[:, 2], 10) + NEAR_CLUSTER_M
    core = pts[near]
    if len(core) < NEAR_CLUSTER_MIN_PX:
        return None
    lo, hi = np.percentile(core, [5, 95], axis=0)
    if max(hi[0] - lo[0], hi[1] - lo[1]) > NEAR_CLUSTER_MAX_LATERAL_M:
        return None
    return {"centroid_m": np.median(core, axis=0).round(5).tolist(), "valid_fraction": round(len(core) / rows.size, 3),
            "cluster_px": int(len(core)), "cluster_extent_m": (hi - lo).round(3).tolist()}


def gripper_in(camera: str, arm=None, frames: int = MARKER_FRAMES, near: dict | None = None) -> dict | None:
    """The gripper's centre in this camera's frame from several frames, or None.

    At one fixed pose the label finder's depth centroid wandered 25 cm between
    frames (2026-10-17 09:40: five frames within 4 cm, one 25 cm behind), so a single
    frame is not a measurement. The median of the frames that agree within
    MARKER_AGREE_M is, provided at least three do.
    """
    seen = []
    for _ in range(frames):
        one = _gripper_once(camera, arm, near)
        if one:
            seen.append(one)
        time.sleep(0.25)
    if len(seen) < 3:
        return None
    pts = np.asarray([s["point"] for s in seen], float)
    med = np.median(pts, axis=0)
    agree = [s for s, p in zip(seen, pts) if np.linalg.norm(p - med) <= MARKER_AGREE_M]
    if len(agree) < 3:
        print(json.dumps({"marker_unstable": {"camera": camera, "frames": len(seen),
                                              "spread_mm": (np.ptp(pts, axis=0) * 1000).round(0).tolist()}}), flush=True)
        return None
    pts = np.asarray([s["point"] for s in agree], float)
    return {"point": np.median(pts, axis=0).round(5).tolist(), "match": round(float(np.mean([s["match"] for s in agree])), 3),
            "valid_fraction": round(float(np.mean([s["valid_fraction"] for s in agree])), 3),
            "frames_agreeing": len(agree), "frames_seen": len(seen),
            "spread_mm": (np.ptp(pts, axis=0) * 1000).round(0).tolist()}


def _gripper_once(camera: str, arm=None, near: dict | None = None) -> dict | None:
    """One frame's gripper centre in the camera frame, gated by the arm's own kinematics.

    With the arm given, every candidate is gated by where the arm's kinematics say the
    gripper is (MARKER_GATE_M): the label finder picks the wrist or the whole arm now
    and then, and one such pose among eleven turned a 12 mm fit into a 39 mm one
    (2026-10-17 09:20). The gate is loose on purpose; it rejects the wrong part, not
    a slightly wrong transform.
    """
    try:
        frame = vision.snapshot(camera)
        found = objects.find("gripper", frame, None)
    except (RuntimeError, OSError, ValueError, KeyError):
        return None                                 # not connected, not streaming, or SAM is restarting
    predicted = _gripper_predicted_cam(arm, camera) if arm is not None else None
    candidates = [(c["match"], c.get("_mask")) for c in sorted(found["found"], key=lambda f: -f["match"])
                  if c["match"] >= 0.85]
    if predicted is not None:
        # The finder does not always propose the gripper. SAM asked at the pixel where
        # the arm's kinematics put the jaw (and a little past it, toward the fingers)
        # returns the part under that pixel; the scoring below tells whether it is
        # the gripper. These carry the finder's floor match so they rank after real ones.
        wrist, jaw = predicted
        axis = (jaw - wrist) / np.linalg.norm(jaw - wrist)
        for point3 in (jaw, jaw + 0.02 * axis, jaw - 0.03 * axis):
            u, v = frame.fx * point3[0] / point3[2] + frame.cx, frame.fy * point3[1] / point3[2] + frame.cy
            if not (0 <= u < frame.rgb.shape[1] and 0 <= v < frame.rgb.shape[0]):
                continue
            try:
                from hub import segment
                masks = segment.segment(frame.rgb, points=[[float(u), float(v)]], labels=[1], part=True)["masks"]
            except Exception:                           # noqa: BLE001 - SAM busy: the finder's candidates remain
                masks = []
            for mask in masks[:1]:
                candidates.append((0.85, mask))
    scored = []
    for match, mask in candidates:
        cand = {"match": match}
        measured = _near_cluster_centre(frame, mask)
        if not measured:
            continue
        centre = np.asarray(measured["centroid_m"])
        along = None
        if predicted is not None:
            wrist, jaw = predicted
            axis = (jaw - wrist) / np.linalg.norm(jaw - wrist)
            along = float((centre - wrist) @ axis)           # the gripper sits ~+0.1 m along; the wrist ~0 or behind
        scored.append((along, cand, measured))
    if near and scored:
        # Without a trustworthy prediction the finder offered the wrist, the forearm by
        # the base and the microscope eyepiece as "the gripper" (2026-10-21, side and
        # head). Two facts pin the real one: where a person marked it at home, and that
        # each calibration pose moves it only by the commanded offset from home.
        if near.get("point") is not None:
            home = np.asarray(near["point"], float)
            scored = [s for s in scored if np.linalg.norm(np.asarray(s[2]["centroid_m"]) - home) <= near["radius_m"]]
        elif near.get("pixel") is not None:
            pu, pv = near["pixel"]
            def _px(s):
                x, y, z = s[2]["centroid_m"]
                return float(np.hypot(frame.fx * x / z + frame.cx - pu, frame.fy * y / z + frame.cy - pv))
            scored = sorted([s for s in scored if _px(s) <= HOME_HINT_MAX_PX], key=_px)[:1]
        if not scored:
            return None
    if not scored:
        return None
    if predicted is not None:
        # The detection furthest along the tool axis from the wrist is the gripper (the
        # finder also offers the wrist and the forearm, 0.05 m behind it, 2026-10-17).
        along, cand, measured = max(scored, key=lambda s: s[0])
        if along < MARKER_ALONG_MIN_M:
            print(json.dumps({"rejected_detection": {"camera": camera, "match": cand["match"],
                                                     "along_tool_mm": round(along * 1000)}}), flush=True)
            return None
    else:
        along, cand, measured = scored[0]
    return {"point": measured["centroid_m"], "match": cand["match"],
            "valid_fraction": measured["valid_fraction"], "cluster_px": measured["cluster_px"],
            "along_tool_mm": None if along is None else round(along * 1000)}


def fit(camera_points: np.ndarray, robot_points: np.ndarray) -> tuple[np.ndarray, float, np.ndarray]:
    """Rigid transform robot = R @ camera + t (Kabsch), dropping the worst outliers."""
    keep = np.ones(len(camera_points), dtype=bool)
    for _ in range(3):
        cam, rob = camera_points[keep], robot_points[keep]
        cc, rc = cam.mean(axis=0), rob.mean(axis=0)
        u, _, vt = np.linalg.svd((cam - cc).T @ (rob - rc))
        d = np.sign(np.linalg.det(vt.T @ u.T))
        rotation = vt.T @ np.diag([1, 1, d]) @ u.T
        translation = rc - rotation @ cc
        residuals = np.linalg.norm(camera_points @ rotation.T + translation - robot_points, axis=1)
        limit = max(3 * np.median(residuals[keep]), 0.01)
        new_keep = residuals < limit
        if new_keep.sum() < 5 or (new_keep == keep).all():
            break
        keep = new_keep
    transform = np.eye(4)
    transform[:3, :3], transform[:3, 3] = rotation, translation
    rms = float(np.sqrt(np.mean(residuals[keep] ** 2)))
    return transform, rms, keep


RUNS = ROOT / "state" / "calibration_runs"


def _save_pose(run_dir: Path, index: int, camera: str, robot_point: list) -> None:
    """Keep what each camera saw at each pose, so a person or an agent who can see can
    mark the gripper afterwards (fit_marked) when the automatic finder takes the wrong part."""
    try:
        f = vision.snapshot(camera)
    except Exception:                                   # noqa: BLE001
        return
    from PIL import Image
    Image.fromarray(f.rgb).save(run_dir / f"{camera}_{index:02d}.jpg", quality=92)
    np.savez_compressed(run_dir / f"{camera}_{index:02d}.npz", depth=f.depth, robot=np.asarray(robot_point),
                        intr=np.asarray([f.fx, f.fy, f.cx, f.cy, f.scale_x, f.scale_y, f.unix_s]))


def fit_marked(run_dir: Path, marks: dict, by_image: bool = True) -> dict:
    """Calibrate from a recorded run with the gripper marked by someone who can see.

    marks: {camera: {pose_index: [u, v]}} in the saved image's pixels — the same physical
    spot on the gripper in every pose (the centre of the finger base). The sample is that
    pixel at the near surface depth around it (_marked_point). Cutting the part out with
    SAM was tried first and took the wrist cylinder in some poses and one finger in
    others (2026-10-21), so the marked spot itself is the measurement. The fit, the
    checks and the person's approval are unchanged.
    """
    from hub import segment
    from hub.motion import Arm
    run = json.loads((run_dir / "run.json").read_text())
    marks = {camera: refine_marks(run_dir, camera, by_pose) for camera, by_pose in marks.items()}
    samples = {}
    for camera, by_pose in marks.items():
        samples[camera] = []
        for index, (u, v) in sorted(((int(k), val) for k, val in by_pose.items())):
            data = np.load(run_dir / f"{camera}_{index:02d}.npz")
            from PIL import Image
            rgb = np.asarray(Image.open(run_dir / f"{camera}_{index:02d}.jpg").convert("RGB"))
            fx, fy, cx, cy, sx, sy, unix_s = data["intr"].tolist()
            frame = vision.Frame(camera, rgb, data["depth"], fx, fy, cx, cy, sx, sy, unix_s)
            measured = _marked_point(frame, float(u), float(v))
            if not measured:
                print(json.dumps({"mark_unusable": {"camera": camera, "pose": index}}), flush=True)
                continue
            samples[camera].append({"robot": data["robot"].tolist(), "point": measured["centroid_m"],
                                    "valid_fraction": measured["valid_fraction"], "marked_px": [u, v],
                                    "pose": index, "intr": [fx, fy, cx, cy]})
    arm = Arm(run["arm"])
    if by_image:
        return _fit_rgb_and_record(arm, run, samples, run_dir)
    return _fit_and_record(arm, run["arm"], samples, np.asarray(run["start_ee_m"]),
                           np.asarray(run["start_rotation"]), list(marks), [],
                           method_extra=f"; gripper marked by an agent on the saved images of {run_dir.name}",
                           start_q=run["start_q_rad"])


MARK_WINDOW_PX = 10              # depth is read within this radius of a marked pixel (RGB pixels)


def _marked_point(frame, u: float, v: float) -> dict | None:
    """The 3D point at a marked RGB pixel: the near surface's depth around it (the 25th
    percentile of valid depths within MARK_WINDOW_PX, so the background behind a thin
    part does not pull it back), back-projected through that pixel."""
    du, dv = u / frame.scale_x, v / frame.scale_y
    r = max(1, int(round(MARK_WINDOW_PX / max(frame.scale_x, 1e-6))))
    h, w = frame.depth.shape[:2]
    patch = frame.depth[max(0, int(dv) - r):min(h, int(dv) + r + 1), max(0, int(du) - r):min(w, int(du) + r + 1)]
    valid = patch[np.isfinite(patch) & (patch > 0.05)]
    if valid.size < 3:
        return None
    z = float(np.percentile(valid, 25))
    near = valid[np.abs(valid - z) < 0.03]
    return {"centroid_m": [round((u - frame.cx) * z / frame.fx, 5), round((v - frame.cy) * z / frame.fy, 5), round(z, 5)],
            "valid_fraction": round(float(near.size) / float(patch.size), 3)}


TEMPLATE_HALF_PX = 32             # the gripper patch around the first pose's mark
SEARCH_HALF_PX = 60               # where to look for it around each rough mark
TEMPLATE_SCALES = (0.92, 0.96, 1.0, 1.04, 1.08)   # the poses change the distance by a few per cent


def refine_marks(run_dir: Path, camera: str, by_pose: dict) -> dict:
    """Make the marks the same physical spot in every pose.

    Calibration poses only translate the gripper, so it looks the same in every image.
    The patch around the first pose's mark is found in each other image (normalised
    cross-correlation, a few scales, within SEARCH_HALF_PX of the rough mark), and the
    match gives that pose's mark. Hand marks were consistent only to 10-30 px
    (2026-10-21); a matched patch is consistent to a pixel or two. A pose whose best
    match is weak keeps its hand mark and is reported.
    """
    import cv2
    poses = sorted(by_pose, key=int)
    def gray(i):
        img = cv2.imread(str(run_dir / f"{camera}_{int(i):02d}.jpg"))
        return None if img is None else cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    ref_i = poses[0]
    ref = gray(ref_i)
    if ref is None:
        # A run's pictures go to the lab archive and are removed here once they are old
        # (2026-12-06), so there may be nothing left to match against. The marks given are
        # still marks: hand them back unchanged rather than failing the fit (2026-12-13).
        print(json.dumps({"refine_marks": {"camera": camera, "kept_the_marks_given":
                                           f"no {camera} pictures in {run_dir.name}"}}), flush=True)
        return {i: [float(by_pose[i][0]), float(by_pose[i][1])] for i in poses}
    ru, rv = map(int, map(round, by_pose[ref_i]))
    h = TEMPLATE_HALF_PX
    tmpl = ref[rv - h:rv + h, ru - h:ru + h]
    out = {ref_i: [float(ru), float(rv)]}
    for i in poses[1:]:
        u0, v0 = by_pose[i]
        img = gray(i)
        best = _match_patch(tmpl, img, u0, v0) if img is not None else (-1.0, None)
        if best[1] is not None and best[0] >= 0.6:
            out[i] = [round(best[1][0], 1), round(best[1][1], 1)]
        else:
            out[i] = [float(u0), float(v0)]
            print(json.dumps({"weak_template_match": {"camera": camera, "pose": int(i), "score": round(best[0], 3)}}),
                  flush=True)
    return out


def _match_patch(tmpl, img, u0: float, v0: float) -> tuple:
    """(score, (u, v)): where the gripper patch tmpl is in img, near (u0, v0)."""
    import cv2
    u0, v0 = int(round(u0)), int(round(v0))
    s = SEARCH_HALF_PX + tmpl.shape[0] // 2
    y1, x1 = max(0, v0 - s), max(0, u0 - s)
    window = img[y1:v0 + s, x1:u0 + s]
    best = (-1.0, None)
    for scale in TEMPLATE_SCALES:
        t_s = cv2.resize(tmpl, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
        if t_s.shape[0] >= window.shape[0] or t_s.shape[1] >= window.shape[1]:
            continue
        res = cv2.matchTemplate(window, t_s, cv2.TM_CCOEFF_NORMED)
        _, score, _, loc = cv2.minMaxLoc(res)
        if score > best[0]:
            best = (score, (x1 + loc[0] + t_s.shape[1] / 2.0, y1 + loc[1] + t_s.shape[0] / 2.0))
    return best


def _reference(camera: str) -> tuple[Path, dict] | None:
    """(run_dir, first marked sample) of the camera's latest marked calibration: the
    record on file (approved or withdrawn), else the one awaiting approval.

    The patch everything else looks for is cut out of that sample's own picture, so a
    record whose picture is gone is no reference. The runs' pictures are sent to the lab
    archive and removed here once they are old (2026-12-06) while the directories stay,
    and on 2026-12-13 every record on file pointed at an emptied one. Skip such a record
    and let the next candidate answer."""
    for name in (f"{camera}.json", f"{camera}.pending.json"):
        path = CALIBRATION / name
        if not path.is_file():
            continue
        record = json.loads(path.read_text())
        samples = [x for x in record.get("samples") or [] if "marked_px" in x and "pose" in x]
        method = record.get("method") or ""
        run_dir = record.get("run_dir") or (
            str(RUNS / method.split("images of ")[1].split(" ")[0].rstrip(";")) if "images of " in method else None)
        if run_dir and not Path(run_dir).is_absolute():
            run_dir = str(ROOT / run_dir)                   # records written with a path relative to the hub
        if not samples or not run_dir:
            continue
        first = min(samples, key=lambda x: x["pose"])
        if (Path(run_dir) / f"{camera}_{first['pose']:02d}.jpg").is_file():
            return Path(run_dir), first
    return None


VIEW_MOVED_PX = 5.0               # background shift that means the camera moved: ~0.4 deg, a few mm at the gripper
VIEW_MOVED_DEG = 0.5
VIEW_MIN_INLIERS = 30


def view_shift(camera: str, frame=None) -> dict:
    """How far the camera's view has moved since its calibration, nothing moved.

    The image at the calibration's first pose is compared with a frame now: ORB
    features, one similarity transform by RANSAC. The arm is wherever it is, so its
    features fall out as outliers and the static bench decides. A camera that sat
    still read 0-1 px; the same frame shifted 10 px read 10.0-10.4 px (2026-10-21).
    The table check alone sees a tilt, not a slide.
    """
    import cv2
    ref = _reference(camera)
    if ref is None:
        return {"camera": camera, "known": False, "reason": "no marked calibration to compare with"}
    run_dir, first = ref
    old = cv2.imread(str(run_dir / f"{camera}_{first['pose']:02d}.jpg"), cv2.IMREAD_GRAYSCALE)
    frame = frame or vision.snapshot(camera)
    now = cv2.cvtColor(frame.rgb, cv2.COLOR_RGB2GRAY)
    if old is None:
        return {"camera": camera, "known": False, "reason": "the calibration's image is gone"}
    if old.shape != now.shape:
        # A different stream (front and rear camera switched, a replaced phone): changed.
        return {"camera": camera, "known": True, "moved": True,
                "reason": f"image size {now.shape[1]}x{now.shape[0]}, calibrated at {old.shape[1]}x{old.shape[0]}"}
    orb = cv2.ORB_create(3000)
    k1, d1 = orb.detectAndCompute(old, None)
    k2, d2 = orb.detectAndCompute(now, None)
    if d1 is None or d2 is None:
        return {"camera": camera, "known": False, "reason": "no features (dark?)"}
    matches = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True).match(d1, d2)
    p1 = np.float32([k1[m.queryIdx].pt for m in matches])
    p2 = np.float32([k2[m.trainIdx].pt for m in matches])
    if len(matches) < VIEW_MIN_INLIERS:
        return {"camera": camera, "known": False, "reason": f"{len(matches)} feature matches"}
    A, inliers = cv2.estimateAffinePartial2D(p1, p2, ransacReprojThreshold=3.0)
    inliers = inliers.ravel().astype(bool) if inliers is not None else np.zeros(len(p1), bool)
    if A is None or inliers.sum() < VIEW_MIN_INLIERS:
        return {"camera": camera, "known": False, "reason": f"{int(inliers.sum())} consistent matches"}
    shift = float(np.median(np.linalg.norm(p2[inliers] - p1[inliers], axis=1)))
    turn = float(np.degrees(np.arctan2(A[1, 0], A[0, 0])))
    return {"camera": camera, "known": True, "shift_px": round(shift, 1), "rotation_deg": round(turn, 2),
            "inliers": int(inliers.sum()), "moved": shift > VIEW_MOVED_PX or abs(turn) > VIEW_MOVED_DEG,
            "compared_with": f"{run_dir.name}/{camera}_{first['pose']:02d}.jpg"}


GLOBAL_SCALES = (0.8, 0.86, 0.92, 0.96, 1.0, 1.04, 1.08, 1.16, 1.25)   # the camera may have moved closer or further


def auto_marks(run_dir: Path, camera: str) -> dict | None:
    """Marks for a recorded run without anyone looking.

    The gripper patch from the camera's last marked calibration is found at the first
    pose (near where the old registration puts it, else anywhere at a range of
    scales). Every other pose is looked for near where the old registration puts it,
    corrected by the first pose's miss, and refine_marks makes them one spot. A
    whole-image search at every pose took a look-alike in 9 of 16 side images
    (2026-10-21). None when there is no earlier calibration to take the patch from or
    the gripper is not found: then someone marks the images (--marks)."""
    import cv2
    ref = _reference(camera)
    if ref is None:
        return None
    ref_dir, first = ref
    record = None
    for name in (f"{camera}.json", f"{camera}.pending.json"):
        if (CALIBRATION / name).is_file():
            record = json.loads((CALIBRATION / name).read_text())
            if record.get("T_robot_camera") and record.get("marker_offset"):
                break
    img = cv2.imread(str(ref_dir / f"{camera}_{first['pose']:02d}.jpg"), cv2.IMREAD_GRAYSCALE)
    if img is None or not (record or {}).get("T_robot_camera") or not (record or {}).get("marker_offset"):
        # Nothing to cut a patch out of, or no fit to predict with: this is a run someone marks.
        print(json.dumps({"auto_marks": {"camera": camera, "no_patch": str(ref_dir)}}), flush=True)
        return None
    u, v = map(int, map(round, first["marked_px"]))
    h = TEMPLATE_HALF_PX
    tmpl = img[v - h:v + h, u - h:u + h]
    T_cam = np.linalg.inv(np.asarray(record["T_robot_camera"], float))
    offset = np.asarray(record["marker_offset"]["d_m"], float)

    def predicted(index: int) -> tuple[float, float]:
        data = np.load(run_dir / f"{camera}_{index:02d}.npz")
        fx, fy, cx, cy = data["intr"][:4]
        pc = T_cam[:3, :3] @ (data["robot"] + offset) + T_cam[:3, 3]
        return fx * pc[0] / pc[2] + cx, fy * pc[1] / pc[2] + cy

    poses = sorted(int(p.stem.split("_")[-1]) for p in run_dir.glob(f"{camera}_*.jpg"))
    poses = [i for i in poses if (run_dir / f"{camera}_{i:02d}.npz").is_file()]   # predicted() needs the pose
    if not poses:
        return None
    gray0 = cv2.imread(str(run_dir / f"{camera}_{poses[0]:02d}.jpg"), cv2.IMREAD_GRAYSCALE)
    if gray0 is None:
        return None
    score, at = _match_patch(tmpl, gray0, *predicted(poses[0]))
    if at is None or score < 0.6:
        for scale in GLOBAL_SCALES:                    # the camera moved far: look everywhere
            t_s = cv2.resize(tmpl, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)
            _, sc, _, loc = cv2.minMaxLoc(cv2.matchTemplate(gray0, t_s, cv2.TM_CCOEFF_NORMED))
            if sc > score:
                score, at = sc, (loc[0] + t_s.shape[1] / 2.0, loc[1] + t_s.shape[0] / 2.0)
    if at is None or score < 0.6:
        print(json.dumps({"auto_marks": {"camera": camera, "not_found_at_first_pose": round(float(score), 3)}}),
              flush=True)
        return None
    pu0, pv0 = predicted(poses[0])
    du, dv = at[0] - pu0, at[1] - pv0
    rough = {str(poses[0]): [at[0], at[1]]}
    for index in poses[1:]:
        pu, pv = predicted(index)
        rough[str(index)] = [pu + du, pv + dv]
    return refine_marks(run_dir, camera, rough)


HOLDOUT_OFFSETS_M = [(0.05, 0.02, 0.02), (-0.02, 0.05, -0.02), (0.02, -0.05, 0.04), (-0.05, -0.02, 0.05)]


def check_marked(arm_name: str, cameras: list[str]) -> dict:
    """Validate approved marked-run calibrations at poses the fit never saw.

    The arm goes zero, home, then to HOLDOUT_OFFSETS_M (translation only, the
    calibration's orientation). At each pose the marked spot is predicted in the image
    from ee() + the recorded marker offset through the registration, and found by
    matching the calibration's own patch from its first pose. The miss, in millimetres
    at the gripper's distance, must be within CHECK_TOLERANCE_M. Needs no tag and no
    detector: --check could judge nothing on 2026-10-21 (no anchor in view).
    """
    import cv2
    from hub.motion import Arm, MotionRefused
    refs = {}
    for camera in cameras:
        record = json.loads((CALIBRATION / f"{camera}.json").read_text())
        run_dir, first = _reference(camera)
        ref = cv2.cvtColor(cv2.imread(str(run_dir / f"{camera}_{first['pose']:02d}.jpg")), cv2.COLOR_BGR2GRAY)
        u, v = map(int, map(round, first["marked_px"]))
        h = TEMPLATE_HALF_PX
        refs[camera] = {"tmpl": ref[v - h:v + h, u - h:u + h],
                        "T_camera_robot": np.linalg.inv(np.asarray(record["T_robot_camera"], float)),
                        "offset": np.asarray(record["marker_offset"]["d_m"], float)}
    token, ours = _take_arm(arm_name, "camera calibration check at held-out poses", 900)
    results = {camera: [] for camera in cameras}
    arm = None
    try:
        arm = Arm(arm_name, token=token)
        arm.go_zero()
        arm.hold()
        time.sleep(1.0)
        start = arm.ee().copy()
        for offset in HOLDOUT_OFFSETS_M:
            try:
                arm.move_to(start + np.asarray(offset))
            except (MotionRefused, RuntimeError) as exc:
                print(json.dumps({"skipped": list(offset), "reason": str(exc)[:120]}), flush=True)
                arm.hold()
                continue
            arm.hold()
            time.sleep(1.0)
            ee = arm.ee()
            for camera, r in refs.items():
                f = vision.snapshot(camera)
                pc = r["T_camera_robot"][:3, :3] @ (ee + r["offset"]) + r["T_camera_robot"][:3, 3]
                pu, pv = f.fx * pc[0] / pc[2] + f.cx, f.fy * pc[1] / pc[2] + f.cy   # RGB pixels, as the marks
                score, found = _match_patch(r["tmpl"], cv2.cvtColor(f.rgb, cv2.COLOR_RGB2GRAY), pu, pv)
                if found is None or score < 0.6:
                    results[camera].append({"offset": list(offset), "found": False, "score": round(float(score), 3)})
                    continue
                px = float(np.hypot(found[0] - pu, found[1] - pv))
                results[camera].append({"offset": list(offset), "miss_px": round(px, 1),
                                        "miss_mm": round(float(px * pc[2] / f.fx * 1000), 1)})
    finally:
        if arm is not None:
            try:
                arm.go_zero()
                arm.hold()
            except Exception:                           # noqa: BLE001
                pass
        _give_back(arm_name, token, ours)
    out = {}
    for camera, rows in results.items():
        misses = [float(x["miss_mm"]) for x in rows if "miss_mm" in x]
        worst = max(misses) if misses else None
        out[camera] = {"poses": rows, "worst_mm": worst,
                       "still_valid": bool(len(misses) >= 3 and worst <= CHECK_TOLERANCE_M * 1000)}
    return out


RGB_SIGMA_PX = 4.0                # a mark is good to a few pixels
DEPTH_SIGMA_M = 0.03              # the LiDAR depth of a dark gripper is not: it only sets the distance
TABLE_SIGMA_DEG = 1.0
DEPTH_ACCEPT_M = 0.05             # depth residual allowed; the image residual is what is judged


def _fit_rgb_and_record(arm, run: dict, samples: dict, run_dir: Path) -> dict:
    """Camera pose from marked pixels, depth only loosely, the table level.

    The marked spot's robot position is ee() plus the CAD marker offset (constant over
    the translation-only poses). Unknowns: the camera's rotation and position. Residuals:
    reprojection of each robot point against its mark (RGB_SIGMA_PX), its depth against
    the measured near depth (DEPTH_SIGMA_M), and the table normal against the arm's
    vertical (TABLE_SIGMA_DEG). Judged on the image residual expressed in millimetres at
    the gripper's distance (ACCEPT_RMS_M), with depth allowed DEPTH_ACCEPT_M — the
    operator's rule of 2026-10-21: depth can be loose, the image must fit.
    """
    from scipy.optimize import least_squares
    from scipy.spatial.transform import Rotation
    report = {}
    up_robot = arm_vertical(arm)
    for camera, pairs in samples.items():
        record = {"camera": camera, "arm": run["arm"], "created_s": time.time(),
                  "created": time.strftime("%Y-%m-%d %H:%M"), "pairs": len(pairs),
                  "method": f"gripper marked on the images of {run_dir.name} by an agent; camera pose by "
                            "reprojection of the marked spot (ee + CAD marker offset), depth as a loose prior, "
                            "table level",
                  "frame": "robot frame of hub.motion (the frame move_to and ee() use)",
                  "valid_while": "this camera and the arm's base have not moved",
                  "start_ee_m": run["start_ee_m"], "calibration_rotation": run["start_rotation"],
                  "run_dir": str(run_dir)}
        if len(pairs) < 6:
            record.update(accepted=False, reason=f"only {len(pairs)} marked poses; need 6")
            write_candidate(camera, record, record["reason"])
            report[camera] = {k: record.get(k) for k in ("accepted", "pairs", "reason")}
            continue
        cam = np.asarray([s["point"] for s in pairs]); rob = np.asarray([s["robot"] for s in pairs])
        px = np.asarray([s["marked_px"] for s in pairs], float); fx, fy, cx, cy = pairs[0]["intr"]
        init, _, _ = fit(cam, rob)                       # depth-based start: robot = T @ camera
        offset = marker_offset(arm, camera, init, q=run["start_q_rad"])
        rob_m = rob + offset                             # the marked spot in the robot frame
        T0 = np.linalg.inv(init)                         # camera = T0 @ robot
        normal = table_normal(camera)

        def unpack(x):
            return Rotation.from_rotvec(x[:3]).as_matrix(), x[3:6]

        def residuals(x, keep):
            R, tvec = unpack(x)
            pc = rob_m[keep] @ R.T + tvec
            uv = np.c_[fx * pc[:, 0] / pc[:, 2] + cx, fy * pc[:, 1] / pc[:, 2] + cy]
            r = [((uv - px[keep]) / RGB_SIGMA_PX).ravel(), (pc[:, 2] - cam[keep, 2]) / DEPTH_SIGMA_M]
            if normal is not None:
                c = abs(float(np.clip((R @ up_robot) @ normal, -1, 1)))
                r.append(np.array([np.degrees(np.arccos(c)) / TABLE_SIGMA_DEG]))
            return np.concatenate(r)

        x0 = np.r_[Rotation.from_matrix(T0[:3, :3]).as_rotvec(), T0[:3, 3]]
        keep = np.ones(len(pairs), bool)
        for _ in range(3):                               # drop gross mis-marks, then refit
            sol = least_squares(residuals, x0, args=(keep,), loss="soft_l1")
            R, tvec = unpack(sol.x)
            pc = rob_m @ R.T + tvec
            uv = np.c_[fx * pc[:, 0] / pc[:, 2] + cx, fy * pc[:, 1] / pc[:, 2] + cy]
            err_px = np.linalg.norm(uv - px, axis=1)
            new_keep = err_px < max(3 * np.median(err_px), 8.0)
            x0 = sol.x
            if new_keep.sum() < 6 or (new_keep == keep).all():
                break
            keep = new_keep
        lateral_mm = err_px * pc[:, 2] / fx * 1000
        depth_mm = np.abs(pc[:, 2] - cam[:, 2]) * 1000
        rms = float(np.sqrt(np.mean((lateral_mm[keep] / 1000) ** 2)))
        depth_rms = float(np.sqrt(np.mean((depth_mm[keep] / 1000) ** 2)))
        transform = np.eye(4)
        transform[:3, :3], transform[:3, 3] = R.T, -R.T @ tvec     # robot = transform @ camera
        checks = independent_checks(camera, transform)
        ok = rms <= ACCEPT_RMS_M and depth_rms <= DEPTH_ACCEPT_M and checks["pass"]
        record.update(T_robot_camera=transform.round(6).tolist(), rms_m=round(rms, 4),
                      depth_rms_m=round(depth_rms, 4), inliers=int(keep.sum()),
                      per_pose_image_px=[round(float(v), 1) for v in err_px],
                      per_pose_residual_mm=[round(float(v), 1) for v in lateral_mm],
                      per_pose_depth_mm=[round(float(v), 1) for v in depth_mm],
                      marker_offset={"d_m": offset.round(4).tolist(), "how": "gripper CAD at the start pose"},
                      independent_checks=checks, samples=pairs, accepted=ok,
                      reason=None if ok else (f"image residual {rms * 1000:.0f} mm exceeds {ACCEPT_RMS_M * 1000:.0f} mm"
                                              if rms > ACCEPT_RMS_M else
                                              f"depth residual {depth_rms * 1000:.0f} mm exceeds {DEPTH_ACCEPT_M * 1000:.0f} mm"
                                              if depth_rms > DEPTH_ACCEPT_M else f"independent checks failed: {checks}"))
        extra = None
        if ok:
            record["accepted"] = False
            record["passed_automatic_checks"] = True
            extra = propose(camera, record, f"agent-marked run {run_dir.name} (hub/calibrate.py --marks)", arm)
        else:
            write_candidate(camera, record, record["reason"])
        report[camera] = {k: record.get(k) for k in ("accepted", "pairs", "inliers", "rms_m", "depth_rms_m", "reason",
                                                      "passed_automatic_checks", "per_pose_image_px")}
        if extra:
            report[camera]["accepted"] = extra.get("accepted", False)
            report[camera]["recorded" if extra.get("accepted") else "awaiting_permission"] = extra
    return report


def _home_hint(camera: str) -> dict | None:
    """The pixel where a person marked the gripper with the arm at home
    (site/registry/devices.json gripper_home_px, fractions of the analysis frame)."""
    from hub import registry
    for cfg in registry.DEVICES["cameras"].values():
        if cfg["name"] == camera and cfg.get("gripper_home_px"):
            meta = json.loads((ROOT / "state" / "frames" / f"{camera}.json").read_text())
            w, h = meta["intrinsics"]["rgb_size"]
            fu, fv = cfg["gripper_home_px"]
            return {"pixel": (fu * (w - 1), fv * (h - 1))}
    return None


def _fit_and_record(arm, arm_name: str, samples: dict, start, start_rotation, cameras: list[str],
                    skipped: list[str], method_extra: str = "", start_q=None) -> dict:
    """Fit each camera's samples, check them, and file the result (candidate, or a proposal
    for a person to approve). Shared by the automatic run and the agent-marked one."""
    CALIBRATION.mkdir(parents=True, exist_ok=True)
    report, report_extra = {}, {}
    for camera, pairs in samples.items():
        record = {"camera": camera, "arm": arm_name, "created_s": time.time(),
                  "created": time.strftime("%Y-%m-%d %H:%M"), "pairs": len(pairs),
                  "method": "gripper as marker; translation-only poses; Kabsch fit with "
                            "outlier rejection; the gripper's visible-centre offset is folded "
                            "into the translation" + method_extra,
                  "frame": "robot frame of hub.motion (the frame move_to and ee() use)",
                  "valid_while": "this camera and the arm's base have not moved",
                  "start_ee_m": [round(v, 4) for v in start.tolist()],
                  "calibration_rotation": start_rotation.round(6).tolist()}
        if len(pairs) < 6:
            record.update(accepted=False, reason=f"only {len(pairs)} poses where the camera "
                                                  f"saw the gripper well; need 6")
        else:
            cam = np.asarray([p["point"] for p in pairs])
            rob = np.asarray([p["robot"] for p in pairs])
            transform, rms, keep = fit(cam, rob)
            per_pose = np.linalg.norm(cam @ transform[:3, :3].T + transform[:3, 3] - rob, axis=1)
            record["per_pose_residual_mm"] = [round(float(v) * 1000, 1) for v in per_pose]
            record["outliers_dropped"] = int((~keep).sum())
            # Translation-only poses pin the position and leave the rotation loose
            # (several degrees). The table's normal, which must be the arm's vertical,
            # fixes it — the step that made the 10-09 calibration right.
            normal = table_normal(camera)
            if normal is not None:
                constrained = constrained_fit(cam[keep], rob[keep], normal, arm_vertical(arm))
                res = np.linalg.norm(cam[keep] @ constrained[:3, :3].T + constrained[:3, 3] - rob[keep], axis=1)
                record["rotation_from"] = "table normal = arm vertical (constrained Kabsch)"
                record["point_rms_unconstrained_m"] = round(rms, 4)
                transform, rms = constrained, float(np.sqrt(np.mean(res ** 2)))
            else:
                record["rotation_from"] = "points only (no table plane seen)"
            # The marker is the gripper's near depth cluster, not the flange: the fit
            # maps that cluster onto ee(), so every camera point carries the
            # cluster-to-flange offset (5-10 cm). Measured, not assumed: translation
            # ICP of the gripper's depth onto its posed CAD at the start pose, as the
            # 10-09 refinement did. Inconsistent frames mean the gripper was not seen
            # cleanly; the run is then refused rather than shifted by a guess.
            if hasattr(arm, "_fk_pose"):
                d = marker_offset(arm, camera, transform, q=start_q)
                transform[:3, 3] += d
                record["marker_offset"] = {"d_m": d.round(4).tolist(),
                                           "how": "the marker (the gripper's near depth cluster) sits this far from "
                                                  "ee() by the gripper CAD at the start wrist orientation; added to "
                                                  "the translation"}
            else:
                # The SO-101 (partnerlab, 2026-11-07): the hub has no CAD of its gripper, so the offset between
                # the seen gripper and the API's tool point stays folded into the fit, as stated here.
                record["marker_offset"] = {"d_m": [0.0, 0.0, 0.0],
                                           "how": "not corrected: no CAD of this arm's gripper in the hub; the seen "
                                                  "gripper's offset from the tool point is folded into the fit"}
            checks = independent_checks(camera, transform)
            ok = rms <= ACCEPT_RMS_M and checks["pass"]
            record.update(T_robot_camera=transform.round(6).tolist(), rms_m=round(rms, 4),
                          inliers=int(keep.sum()), accepted=ok, independent_checks=checks,
                          reason=None if ok else (
                              f"fit residual {rms * 1000:.0f} mm exceeds {ACCEPT_RMS_M * 1000:.0f} mm"
                              if rms > ACCEPT_RMS_M else f"independent checks failed: {checks}"))
        record["samples"] = pairs
        if record.get("accepted"):
            # Passed every automatic check: the record if a person allowed the run beforehand (propose).
            record["accepted"] = False
            record["passed_automatic_checks"] = True
            report_extra[camera] = propose(camera, record, "measured run (hub/calibrate.py)", arm)
        else:
            # A refused run never replaces a record; it is kept beside it to read.
            write_candidate(camera, record, record.get("reason") or "refused")
        report[camera] = {k: record.get(k) for k in ("accepted", "pairs", "inliers", "rms_m", "reason",
                                                      "independent_checks", "passed_automatic_checks")}
        if camera in report_extra:
            extra = report_extra[camera]
            report[camera]["accepted"] = extra.get("accepted", False)
            report[camera]["recorded" if extra.get("accepted") else "awaiting_permission"] = extra
    try:
        from hub import notes
        who = identity.current_member() or "operator"
        notes.post(who, "[calibration] " + "; ".join(
            f"{c}: {'registered' if report.get(c, {}).get('accepted') else 'refused'}"
            f" (rms {report.get(c, {}).get('rms_m')} m)" for c in cameras) +
            f" — by {who} with hub/calibrate.py")
    except Exception:                                   # noqa: BLE001
        pass
    if skipped:
        report["skipped_not_streaming"] = skipped
    report["next"] = ("validate before relying on it: move to a few poses outside the fit and run "
                      "--check; refuse a camera whose error there exceeds "
                      f"{CHECK_TOLERANCE_M * 1000:.0f} mm")
    return report


def calibrate(arm_name: str, cameras: list[str], record_only: bool = False, use_detector: bool = False) -> dict:
    """Move through the poses and record every camera; then mark the gripper from the
    camera's last calibration (auto_marks) and fit by reprojection (fit_marked) — the
    way side, head and realsense were calibrated on 2026-10-21 (1.5-4.8 mm). The
    detector path (use_detector) took the wrist and the microscope that day."""
    from hub import registry
    from hub.motion import Arm, MotionRefused
    # Only cameras that are streaming now. A camera that is not plugged in would
    # otherwise be written down as refused for "0 poses", which reads like a fault.
    live = {c["name"] for c in registry.published_cameras() if c["streaming"]}
    skipped = [c for c in cameras if c not in live]
    cameras = [c for c in cameras if c in live]
    if not cameras:
        return {"calibrated": [], "skipped_not_streaming": skipped,
                "note": "no requested camera is streaming; nothing was moved"}
    # Light first: in the dark the detector sees nothing and eleven poses are wasted
    # (2026-10-16 19:10, mean brightness 1/255 — the run found the gripper in no pose).
    dark = [c for c in cameras if bench_brightness(c) < DARK_BELOW]
    if dark:
        return {"calibrated": [], "refused_before_moving": f"bench too dark on {dark} (mean brightness below "
                                                           f"{DARK_BELOW}/255); turn the light on, or use --when-light"}
    token, ours = _take_arm(arm_name, "camera-to-arm calibration", 1800)
    # Everything up to the guarded pose loop gives the lease back if it fails: on 2026-11-06
    # an error here (an arm file unreadable for a sealed experiment) kept the arm leased for its
    # full 30 minutes, and every session in that time found the arm taken.
    try:
        arm = Arm(arm_name, token=token)
        # Always the same poses: zero, then home, then the offsets around home. A
        # calibration that started wherever the arm happened to be measured a different
        # (and once, a cluttered) volume each time.
        arm.go_zero()
        arm.hold()
        time.sleep(1.0)
        # The marker must be seen at home before anything moves; if the detector does not
        # find the gripper here it will not find it at the other ten poses either.
        # record_only: move through the poses and keep the images, find nothing — someone who
        # can see marks the gripper afterwards (fit_marked). For when the finder takes the wrong part.
        detect = use_detector and not record_only
        home_seen = {c: (gripper_in(c, arm, near=_home_hint(c)) if detect else None) for c in cameras}
        unseen = [c for c, s in home_seen.items() if s is None] if detect else []
    except BaseException:
        _give_back(arm_name, token, ours)
        raise
    if unseen:
        _give_back(arm_name, token, ours)
        return {"calibrated": [], "refused_before_moving": f"the gripper is not detected at the home pose by "
                                                           f"{unseen}: label it in the current light "
                                                           f"(label_object name=gripper, a box round the real "
                                                           f"gripper), then run again; nothing moved"}
    try:
        start = arm.ee().copy()
        start_rotation = ee_rotation(arm)
    except BaseException:                               # the lease goes back on any failure here too
        _give_back(arm_name, token, ours)
        raise
    samples = {camera: [] for camera in cameras}
    run_dir = RUNS / time.strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "run.json").write_text(json.dumps({
        "arm": arm_name, "cameras": cameras, "start_ee_m": start.tolist(), "start_q_rad": arm.q().tolist(),
        "start_rotation": start_rotation.tolist(), "created": time.strftime("%Y-%m-%d %H:%M")}, indent=1))
    pose_index = 0
    try:
        for offset in [(0, 0, 0)] + OFFSETS_M:
            target = start + np.asarray(offset)
            if any(offset):
                try:
                    arm.move_to(target)
                except (MotionRefused, RuntimeError) as exc:
                    # A refused pose, or one where static friction swallowed the last small
                    # correction and the tracking guard fired: this pose is skipped, the run
                    # goes on. Eight of eleven poses still fit; losing the run did not.
                    print(json.dumps({"skipped": list(offset), "reason": str(exc)[:120]}), flush=True)
                    try:
                        arm.hold()
                    except Exception:                   # noqa: BLE001
                        pass
                    continue
            arm.hold()
            time.sleep(1.0)
            reached = arm.ee().tolist()
            for camera in cameras:
                _save_pose(run_dir, pose_index, camera, reached)
            pose_index += 1
            for camera in (cameras if detect else []):
                seen = gripper_in(camera, arm, near={"point": home_seen[camera]["point"],
                                                     "radius_m": float(np.linalg.norm(offset)) + NEAR_HOME_MARGIN_M})
                if seen:
                    samples[camera].append({"robot": reached, **seen})
            print(json.dumps({"at": [round(v, 4) for v in reached],
                              "seen_by": [c for c in cameras if samples[c] and samples[c][-1]["robot"] == reached]}),
                  flush=True)
    finally:
        _leave(arm, start, ours)
        _give_back(arm_name, token, ours)

    if record_only:
        return {"recorded": str(run_dir), "poses": pose_index,
                "next": "mark the gripper on each image, then: python3 hub/calibrate.py --marks <file>"}
    if not detect:
        marks = {c: auto_marks(run_dir, c) for c in cameras}
        found = {c: m for c, m in marks.items() if m}
        report = fit_marked(run_dir, found) if found else {}
        unmarked = [c for c, m in marks.items() if not m]
        if unmarked:
            report["needs_marks"] = {"cameras": unmarked, "run_dir": str(run_dir),
                                     "how": "mark one spot on the gripper (the centre of the finger base) in each "
                                            "<camera>_NN.jpg, then python3 hub/calibrate.py --marks <file>; "
                                            "later runs find it from that calibration"}
        report["pose_images"] = str(run_dir)
        return report
    report = _fit_and_record(arm, arm_name, samples, start, start_rotation, cameras, skipped)
    report["pose_images"] = str(run_dir)
    return report


def ee_rotation(arm) -> np.ndarray:
    """The tool's rotation in the arm's base frame. The Piper reports it in full; the SO-101's
    API reports only the tool axis (partnerlab, 2026-11-07: the calibration stopped on the
    Piper-only call), so there the frame is built from that axis and the base x axis. Its roll
    about the tool axis is then a convention, which is all the record and the later
    "has the tool turned" check need on an arm whose wrist roll is held fixed."""
    rpc = getattr(arm, "rpc", None)
    if rpc is not None:
        return np.asarray(getattr(rpc, f"get_{arm.side}_ee_pose")().rotation().as_matrix())
    z = np.asarray(arm.tool_axis(), float)
    z = z / np.linalg.norm(z)
    ref = np.array([1.0, 0.0, 0.0]) if abs(z[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    x = ref - (ref @ z) * z
    x = x / np.linalg.norm(x)
    return np.column_stack([x, np.cross(z, x), z])


def centroid_check_error(predicted, ee, record) -> float:
    """Retain the visible-centre reference after a metric translation refinement.

The legacy fit made that centre coincide with the flange. A CAD-based metric
translation changes its expected position; it does not mean the camera drifted.
The caller still enforces the original wrist-orientation comparison gate.
"""
    offset = np.asarray(record.get('centre_check_offset_robot_m', [0., 0., 0.]), float)
    if offset.shape != (3,) or not np.isfinite(offset).all():
        raise ValueError('Invalid visible-centre check reference')
    return float(np.linalg.norm(np.asarray(predicted)-np.asarray(ee)-offset))


def depth_residual(arm, camera: str, transform=None) -> dict:
    """Does the depth image see the gripper where the transform puts its meshes?

    The gripper's meshes, posed by the arm's own kinematics, are projected through
    the transform into the depth image; where the image has depth at those pixels,
    the measured depth is compared with the mesh point's. A right transform gives a
    small median difference whatever the wrist orientation and however the gripper
    is labelled; a camera that moved gives centimetres. Only the nearest mesh point
    per pixel counts (the visible surface), and pixels that see through to the
    background are kept — they are exactly how a moved camera shows.
    """
    from hub import clearance
    record = json.loads((CALIBRATION / f"{camera}.json").read_text())
    transform = np.asarray(record["T_robot_camera"] if transform is None else transform, float)
    frame = vision.snapshot(camera)
    r6, origin = clearance.link6_pose(arm)
    model = origin + clearance.tool_model() @ r6.T
    cam = (model - transform[:3, 3]) @ transform[:3, :3]
    z = cam[:, 2]
    ok = z > 0.05
    u = (cam[ok, 0] / z[ok] * frame.fx + frame.cx)
    v = (cam[ok, 1] / z[ok] * frame.fy + frame.cy)
    h, w = frame.depth.shape
    col = np.clip(np.round((u + 0.5) / frame.scale_x - 0.5), 0, w - 1).astype(int)
    row = np.clip(np.round((v + 0.5) / frame.scale_y - 0.5), 0, h - 1).astype(int)
    inside = (u >= 0) & (u < frame.rgb.shape[1]) & (v >= 0) & (v < frame.rgb.shape[0])
    nearest: dict = {}
    for r, c, depth in zip(row[inside], col[inside], z[ok][inside]):
        key = (int(r), int(c))
        if key not in nearest or depth < nearest[key]:
            nearest[key] = depth
    measured, predicted = [], []
    for (r, c), depth in nearest.items():
        d = float(frame.depth[r, c])
        if np.isfinite(d) and 0.05 < d < 5.0:
            measured.append(d)
            predicted.append(depth)
    if len(measured) < 30:
        return {"checked": False, "reason": f"only {len(measured)} gripper pixels with depth"}
    diff = np.asarray(measured) - np.asarray(predicted)
    return {"checked": True, "pixels": len(measured), "median_residual_m": round(float(np.median(np.abs(diff))), 4),
            "signed_median_m": round(float(np.median(diff)), 4)}


def check(arm_name: str, cameras: list[str]) -> dict:
    """Is each registration still right? The gripper is where the transform says.

    Two readings. The depth residual (above) is the one that decides: it needs no
    label and no particular wrist orientation. The older visible-centre comparison is
    reported beside it when the wrist is near the calibration's orientation.
    """
    from hub.motion import Arm
    arm = Arm(arm_name)
    ee = arm.ee()
    rotation = ee_rotation(arm)
    out = {}
    for camera in cameras:
        # The gripper's visible centre sits centimetres from the flange; the fit folded
        # that offset into the translation at one wrist orientation. Compared at
        # another, the check measures the wrist's turn, not the camera's drift.
        path = CALIBRATION / f"{camera}.json"
        record = json.loads(path.read_text()) if path.is_file() else {}
        reference = record.get("calibration_rotation")
        if reference is not None:
            turned = np.degrees(np.arccos(np.clip((np.trace(np.asarray(reference).T @ rotation) - 1) / 2, -1, 1)))
            if turned > MAX_CHECK_TURN_DEG:
                out[camera] = {"checked": False, "reason": f"the wrist is turned {turned:.0f} degrees from the "
                                                           f"calibration's orientation; check at the zero pose"}
                continue
        seen = gripper_in(camera)
        if not seen:
            out[camera] = {"checked": False, "reason": "the gripper is not visible now"}
            continue
        try:
            predicted = vision.to_robot(camera, np.asarray([seen["point"]]))[0]
        except PermissionError as exc:
            out[camera] = {"checked": False, "reason": str(exc)[:120]}
            continue
        error = centroid_check_error(predicted, ee, record)
        out[camera] = {"checked": True, "error_m": round(error, 4),
                       "still_valid": error <= CHECK_TOLERANCE_M}
    # There is no deciding reading from the camera alone. The depth-vs-mesh residual is reported for
    # the eye only: it read 0.43 m on two dark nights (10-17 21:05,
    # 10-18 03:05, no light, the arm folded at zero) and withdrew a calibration that
    # was right — the third false withdrawal by that reading. It does not decide.
    for camera in cameras:
        prior = out.get(camera, {})
        if bench_brightness(camera) < DARK_BELOW:
            out[camera] = {"checked": False, "reason": "dark: nothing to judge by; next time"}
            continue
        try:
            depth = depth_residual(arm, camera)
        except Exception as exc:                        # noqa: BLE001
            depth = {"checked": False, "reason": str(exc)[:120]}
        out[camera] = {"checked": False, "reason": "nothing in view decides from the camera alone",
                       "depth_residual_m_for_the_eye": depth.get("median_residual_m"),
                       "depth_pixels": depth.get("pixels")}
    return out


def arm_vertical(arm) -> np.ndarray:
    """The arm's joint-1 axis in the robot frame: true vertical when its base sits on the table.

    The kit's model mounts the arm on a humanoid's shoulder, so this is not +z
    (it is [0, 0.707, 0.707] for arm1). The SO-101's API models the arm in the URDF's base
    frame, whose z is the shoulder-pan axis; a profile may state it as frame.vertical_m.
    """
    if getattr(arm, "ik", None) is None:
        frame = (getattr(arm, "profile", None) or {}).get("frame") or {}
        v = np.asarray(frame.get("vertical_m", [0.0, 0.0, 1.0]), float)
        return v / np.linalg.norm(v)
    arm.ik.update_configuration(arm.q())
    prefix = "left_arm" if "left_arm" in str(getattr(arm.ik, "ee_frame", "left_arm_ee")) else f"{arm.side}_arm"
    rotation = arm.ik.configuration.get_transform_frame_to_world(f"{prefix}_link1", "body").rotation()
    return np.asarray(rotation.as_matrix())[:, 2]


def table_normal(camera: str, frames: int = 5) -> np.ndarray | None:
    normals = []
    for _ in range(frames):
        try:
            normals.append(np.asarray(vision.table_plane(vision.snapshot(camera))["normal"], float))
        except Exception:                               # noqa: BLE001
            pass
        time.sleep(0.2)
    if len(normals) < 3:
        return None
    normals = [n if n @ normals[0] > 0 else -n for n in normals]
    mean = np.mean(normals, axis=0)
    return mean / np.linalg.norm(mean)


def constrained_fit(cam: np.ndarray, rob: np.ndarray, normal_cam: np.ndarray,
                    vertical_robot: np.ndarray, weight: float = 1.0) -> np.ndarray:
    """Kabsch with one more correspondence: the table's normal must be the arm's vertical.

    Translation-only poses within a few centimetres pin the position well but leave the
    rotation loose (6 degrees here, three centimetres at the table). The table plane,
    measured from thousands of depth points, fixes the tilt at almost no cost to the
    point fit (11.6 -> 12.0 mm on arm1).
    """
    cc, rc = cam.mean(axis=0), rob.mean(axis=0)
    h = (cam - cc).T @ (rob - rc)
    signed = normal_cam
    best = None
    for n in (signed, -signed):
        u, _, vt = np.linalg.svd(h + weight * np.outer(n, vertical_robot))
        d = np.sign(np.linalg.det(vt.T @ u.T))
        rotation = vt.T @ np.diag([1, 1, d]) @ u.T
        rms = np.sqrt(np.mean(np.linalg.norm((cam - cc) @ rotation.T - (rob - rc), axis=1) ** 2))
        if best is None or rms < best[0]:
            best = (rms, rotation)
    rotation = best[1]
    transform = np.eye(4)
    transform[:3, :3], transform[:3, 3] = rotation, rc - rotation @ cc
    return transform


def marker_offset(arm, camera: str, transform: np.ndarray, q=None) -> np.ndarray:
    """How far the calibration's marker sits from ee(), in the robot frame.

    The marker is the gripper's near depth cluster (the camera-facing 10 cm of it),
    not the flange, so a fit that maps it onto ee() leaves every camera point short
    by this vector. The gripper CAD, posed at the start pose (home) and seen from the
    camera through the fitted transform, says where that cluster is: 49 mm along the
    tool on 2026-10-18. Computed from the model, not by ICP of noisy depth (which
    slid onto the wrist in two poses of three that morning).
    """
    from scipy.spatial.transform import Rotation
    from hub import clearance
    q = arm.q() if q is None else np.asarray(q, float)
    pose = arm._fk_pose(q)
    origin = np.asarray(pose.translation(), float)
    r6 = np.asarray(pose.rotation().as_matrix()) @ Rotation.from_euler("xyz", clearance.SITE_IN_LINK6).as_matrix().T
    mount = float((arm.profile.get("tool") or {}).get("mount_rotation_deg", 0.0))
    if mount:
        r6 = r6 @ Rotation.from_euler("z", mount, degrees=True).as_matrix()
    model_robot = origin + clearance.tool_model(float(arm.gripper())) @ r6.T
    Tcr = np.linalg.inv(np.asarray(transform, float))
    model_cam = model_robot @ Tcr[:3, :3].T + Tcr[:3, 3]
    near = model_cam[:, 2] <= np.percentile(model_cam[:, 2], 10) + NEAR_CLUSTER_M
    return np.median(model_robot[near], axis=0) - origin


def mesh_shift(arm, camera: str, transform: np.ndarray, frames: int = 3) -> dict:
    """Translation that puts the camera's depth of the gripper onto the gripper's meshes.

    The point fit treats the gripper's visible centre as the flange; the meshes, posed
    by the arm's own kinematics, say where its surface really is.
    """
    from scipy.spatial import cKDTree
    from hub import clearance
    r6, origin = clearance.link6_pose(arm)
    model = origin + clearance.tool_model(arm.gripper()) @ r6.T
    tree = cKDTree(model)
    shifts, residuals = [], []
    for _ in range(frames):
        frame = vision.snapshot(camera)
        found = [f for f in objects.find("gripper", frame, None)["found"] if f["match"] >= 0.85]
        if not found:
            continue
        # The finder's first hit may be the wrist; take the mask whose near cluster
        # lies furthest along the tool axis (the gripper), as the marker does.
        best, best_along = None, None
        pred = _gripper_predicted_cam(arm, camera)
        for f in found:
            c = _near_cluster_centre(frame, f["_mask"])
            if not c:
                continue
            along = 0.0
            if pred is not None:
                wrist, jaw = pred
                axis = (jaw - wrist) / np.linalg.norm(jaw - wrist)
                along = float((np.asarray(c["centroid_m"]) - wrist) @ axis)
            if best is None or along > best_along:
                best, best_along = f, along
        if best is None:
            continue
        mask = vision._mask_to_depth(frame, best["_mask"]) & vision.valid_depth(frame.depth)
        rows, cols = np.nonzero(mask)
        cam = vision.backproject(frame, rows, cols)
        cloud = cam @ transform[:3, :3].T + transform[:3, 3]
        shift = np.zeros(3)
        for _ in range(30):
            d, idx = tree.query(cloud + shift)
            keep = d < max(np.percentile(d, 60), 0.004)
            shift = shift + np.median(model[idx[keep]] - (cloud + shift)[keep], axis=0)
        shifts.append(shift)
        residuals.append(float(np.median(tree.query(cloud + shift)[0])))
    if not shifts:
        return {"shift_m": [0, 0, 0], "frames": 0}
    shifts = np.asarray(shifts)
    return {"shift_m": np.median(shifts, axis=0).round(4).tolist(), "frames": len(shifts),
            "spread_mm": round(float(np.ptp(np.linalg.norm(shifts, axis=1))) * 1000, 1),
            "median_residual_mm": round(float(np.median(residuals)) * 1000, 1)}


def refine(arm_name: str, camera: str) -> dict:
    """Tighten a recorded calibration without moving: table tilt, then gripper surface."""
    from hub.motion import Arm
    path = CALIBRATION / f"{camera}.json"
    record = json.loads(path.read_text())
    arm = Arm(arm_name)
    cam = np.asarray([s["point"] for s in record["samples"]])
    rob = np.asarray([s["robot"] for s in record["samples"]])
    vertical = arm_vertical(arm)
    normal = table_normal(camera)
    before = np.asarray(record["T_robot_camera"])
    out = {"camera": camera}
    if normal is None:
        out["tilt"] = "no table plane seen; rotation left as fitted"
        transform = before
    else:
        transform = constrained_fit(cam, rob, normal, vertical)
        tilt = lambda T: float(np.degrees(np.arccos(abs((T[:3, :3] @ normal) @ vertical))))  # noqa: E731
        out["table_vs_arm_vertical_deg"] = {"before": round(tilt(before), 1), "after": round(tilt(transform), 1)}
        res = np.linalg.norm(cam @ transform[:3, :3].T + transform[:3, 3] - rob, axis=1)
        out["point_rms_mm"] = round(float(np.sqrt(np.mean(res ** 2))) * 1000, 1)
    shift = mesh_shift(arm, camera, transform)
    transform[:3, 3] += shift["shift_m"]
    out["surface_shift"] = shift
    record["T_robot_camera"] = transform.round(6).tolist()
    record["refined"] = {"when": time.strftime("%Y-%m-%d %H:%M"), **out,
                         "assumes": "the arm's base sits flat on the table"}
    record.pop("frame_correction", None)
    # A refinement is a candidate. Only hub/calibrate.py's own measured run writes the
    # accepted record (the 10-13 silhouette refinement rotated the side camera 12
    # degrees and nothing stopped it). Compare it with --status; adopt it only by
    # re-running the calibration.
    out["written_to"] = str(write_candidate(camera, record, "refinement; not adopted by itself"))
    out["independent_checks"] = independent_checks(camera, transform)
    return out


def mount_rotation(arm_name: str, camera: str = "side", wrist_turns_rad=(0.0,),
                   record: bool = False) -> dict:
    """How the real gripper sits about the tool axis, relative to the URDF.

    The arm holds its pose; the gripper opens and closes in front of the camera. The
    pixels that change are the fingers, and the direction they travel is the model's
    y axis — compared with the projected model at every rotation, that gives the
    angle. Repeating at a second wrist angle checks it is a fixed offset (a joint-6
    zero or how the gripper is bolted on; the two act the same) and not something
    else. --record writes it to site/arms/<arm>.json tool.mount_rotation_deg, which
    check_path and overlay then apply.

    Found this way on 2026-10-09: the gripper sat 40 degrees from the model, and the
    collision check had refused free paths all afternoon.
    """
    from scipy.spatial.transform import Rotation
    from hub import clearance
    from hub.motion import Arm
    token, ours = _take_arm(arm_name, "gripper open/close to measure its mounting angle", 900)
    arm = Arm(arm_name, token=token)
    if any(wrist_turns_rad) and 5 not in arm.profile['driven_joints']:
        _give_back(arm_name, token, ours)
        raise ValueError('joint 6 is outside normal control in this profile (not a physical lock; see site/arms/<arm>.json driven_joints_note); mount calibration then needs wrist_turns_rad=(0.0,)')
    transform = np.asarray(json.loads((CALIBRATION / f"{camera}.json").read_text())["T_robot_camera"])
    q0 = arm.q().copy()
    results = []

    def frames(n=4):
        out = []
        for _ in range(n):
            out.append(vision.snapshot(camera).rgb.astype(float))
            time.sleep(0.25)
        return np.mean(out, axis=0)

    try:
        for turn in wrist_turns_rad:
            if turn:
                arm.move_joints_to(q0 + np.array([0, 0, 0, 0, 0, turn]), duration_s=3.0)
            # measure with the mount rotation NOT applied: we want the raw offset
            saved = (arm.profile.get("tool") or {}).pop("mount_rotation_deg", None)
            r6, origin = clearance.link6_pose(arm)
            if saved is not None:
                arm.profile["tool"]["mount_rotation_deg"] = saved
            arm.grip(1.0, settle_s=2.0)
            opened = frames()
            arm.grip(0.0, settle_s=2.0)
            closed = frames()
            arm.grip(1.0, settle_s=2.0)
            opened_again = frames()
            frame = vision.snapshot(camera)

            def project(points):
                cam = (points - transform[:3, 3]) @ transform[:3, :3]
                return np.c_[cam[:, 0] / cam[:, 2] * frame.fx + frame.cx,
                             cam[:, 1] / cam[:, 2] * frame.fy + frame.cy]

            jaw = project((origin + r6 @ clearance.JAW_POINT_LINK6)[None])[0]
            h, w = opened.shape[:2]
            yy, xx = np.mgrid[0:h, 0:w]
            near = (xx - jaw[0]) ** 2 + (yy - jaw[1]) ** 2 < 140 ** 2
            noise = np.abs(opened - opened_again).sum(2)
            threshold = max(60, 2 * np.percentile(noise[near], 99))
            # Where the fingers are only when open (two blobs, either side) and only
            # when closed (one blob, the middle). The fingers are long along the tool
            # axis and move across it, so a principal axis of the blobs is ambiguous;
            # what is not: from the closed-blob centre, open-only pixels lie on BOTH
            # sides along the travel direction and on ONE side along the tool axis.
            changed = near & (np.abs(opened - closed).sum(2) > threshold)
            if changed.sum() < 50:
                results.append({"wrist_turn_rad": turn, "measured": False,
                                "reason": f"only {int(changed.sum())} pixels changed (image mean "
                                          f"brightness {opened.mean():.0f}/255); is the gripper "
                                          f"in view and the room lit?"})
                continue
            ys, xs = np.nonzero(changed)
            pts = np.c_[xs, ys].astype(float)
            centre = pts.mean(0)
            scores = []
            for angle in range(0, 180, 5):
                rot = Rotation.from_euler("z", angle, degrees=True).as_matrix()
                ends = project(origin + (np.array([[0, -0.05, 0.12], [0, 0.05, 0.12]]) @ rot.T) @ r6.T)
                direction = ends[1] - ends[0]
                direction /= np.linalg.norm(direction)
                along = (pts - centre) @ direction
                balance = min((along > 3).sum(), (along < -3).sum()) / max(1, len(along))
                scores.append((angle, float(balance * np.abs(along).mean())))
            best = max(scores, key=lambda s: s[1])
            xs = pts[:, 0]
            results.append({"wrist_turn_rad": turn, "j6_rad": round(float(arm.q()[5]), 3),
                            "measured": True, "changed_pixels": int(len(xs)),
                            "mount_rotation_deg": best[0], "score": round(best[1], 2),
                            "note": "0 and 180 are the same gripper; the fingers are symmetric"})
    finally:
        arm.grip(1.0, settle_s=1.0)
        if any(wrist_turns_rad):
            arm.move_joints_to(q0, duration_s=3.0)
        arm.hold()
        _give_back(arm_name, token, ours)
    measured = [r for r in results if r["measured"]]
    out = {"camera": camera, "results": results}
    if measured:
        angles = [r["mount_rotation_deg"] for r in measured]
        out["mount_rotation_deg"] = int(round(np.median(angles) / 5) * 5)
        out["spread_deg"] = int(max(angles) - min(angles))
        if record:
            path = ROOT / "site" / "arms" / f"{arm_name}.json"
            profile = json.loads(path.read_text())
            profile.setdefault("tool", {})["mount_rotation_deg"] = out["mount_rotation_deg"]
            profile["tool"]["mount_rotation_note"] = (
                f"measured {time.strftime('%Y-%m-%d %H:%M')} with hub/calibrate.py --mount: finger travel "
                f"direction seen by {camera} at wrist turns {list(wrist_turns_rad)} rad, "
                f"angles {angles}. Re-measure after touching the gripper or joint 6.")
            path.write_text(json.dumps(profile, indent=2) + "\n")
            out["recorded"] = str(path)
            try:
                from hub import notes
                who = identity.current_member() or "operator"
                notes.post(who, f"[calibration] gripper mount rotation recorded as "
                                f"{out['mount_rotation_deg']} deg on {arm_name} by {who}")
            except Exception:                           # noqa: BLE001
                pass
    return out


WATCH_STATE = ROOT / "state" / "calibration_watch.json"


RECALIBRATE_STATE = ROOT / "state" / "calibration_recalibrate.json"
RECALIBRATE_RETRY_S = 6 * 3600


def flag_recalibration(camera: str, why: str) -> None:
    """A check has turned false and the record was withdrawn: calibrate it again."""
    state = json.loads(RECALIBRATE_STATE.read_text()) if RECALIBRATE_STATE.is_file() else {}
    state[camera] = {**state.get(camera, {}), "why": why, "flagged_s": time.time()}
    RECALIBRATE_STATE.write_text(json.dumps(state, indent=1) + "\n")


def _bench_busy(arm_name: str) -> bool:
    """Someone is working here, or the jaws hold something: not the moment to take the arm."""
    from hub import agent_sessions
    # Only sessions working in the hub (a member's workspace, the hub itself) count: one
    # running elsewhere on this machine is not at the bench (operator, 2026-10-27).
    if any(s.get("active") and not s.get("by_hub") and str(s.get("cwd") or "").startswith(str(ROOT))
           for s in agent_sessions.current()):
        return True
    try:
        grip = json.loads((ROOT / "state" / f"{arm_name}.json").read_text()).get("gripper_ratio")
    except (OSError, ValueError):
        return True
    return grip is None or 0.02 < grip < 0.9


def recalibrate_flagged(arm_name: str) -> None:
    """When a check turns false, ask a person, then calibrate again the way that worked.

    Only a camera the watcher has withdrawn (flag_recalibration) is touched, and
    nothing is looked at otherwise. First the person is asked (ask_permission: a
    directive and a note; 2026-10-24, the operator: ask before starting, not for
    approval at the end). Once they allow it, the camera is calibrated by calibrate()
    as soon as the arm is free and the bench is lit: recorded poses, marks from the
    old calibration's patch, a reprojection fit — and the passing result is the
    record, in that person's name (2026-10-21, the operator: when something turns
    false, recalibrate like this).

    Never in the middle of someone's work: on 2026-10-24 a task's lease lapsed while
    the arm held a flask, this took the arm and began folding it to zero with the
    flask in the jaws. So it runs only when no agent session is active on the bench
    and the jaws are empty (closed on nothing or fully open).
    """
    if not RECALIBRATE_STATE.is_file():
        return
    from hub import leases, notes
    state = json.loads(RECALIBRATE_STATE.read_text())
    waiting = []
    for camera, mine in list(state.items()):
        if not permission(camera).get("granted_by"):
            ask_permission(camera, mine.get("why", "withdrawn by the watcher"), arm_name)
            continue
        waiting.append(camera)
    if not waiting or _bench_busy(arm_name):
        return
    for camera in waiting:
        mine = state[camera]
        if time.time() - mine.get("last_attempt_s", 0) < RECALIBRATE_RETRY_S:
            continue
        # A camera is calibrated against the arm its own record names, not against whichever arm this
        # watcher happens to run for. 2026-12-14: the watcher runs for arm1 by default and spent the day
        # recalibrating `side` - the camera that looks at the OTHER table - against it. Every pose came
        # back `"seen_by": []`, each run ended in "needs_marks" so the flag never cleared, and arm1 was
        # taken for eight minutes a time, in the way of the bench that was trying to use it.
        its_arm = arm_of(camera) or arm_name
        if leases.active(leases.connect(), its_arm) is not None or bench_brightness(camera) < DARK_BELOW:
            continue
        grant = permission(camera)
        mine["last_attempt_s"] = time.time()
        RECALIBRATE_STATE.write_text(json.dumps(state, indent=1) + "\n")
        report = calibrate(its_arm, [camera])
        mine["last_report"] = {k: report.get(k) for k in (camera, "needs_marks", "refused_before_moving")}
        recorded = (report.get(camera) or {}).get("recorded")
        if recorded:
            state.pop(camera)
            notes.post("calibration", f"[calibration] {camera} calibrated again and recorded ({mine['why'][:80]}; "
                                      f"allowed by {grant.get('granted_by')})")
        else:
            notes.post("calibration", f"[calibration] {camera}: calibrating again did not pass "
                                      f"({json.dumps(mine['last_report'])[:240]}); retry in "
                                      f"{RECALIBRATE_RETRY_S // 3600} h (the permission stands)")
        print(json.dumps({"unix_s": round(time.time()), "recalibrated": {camera: mine["last_report"]}}), flush=True)
        RECALIBRATE_STATE.write_text(json.dumps(state, indent=1) + "\n")


def watch(arm_name: str, interval_h: float, strikes: int = 2) -> None:
    """Check every registration on a schedule; withdraw one that keeps failing.

    Nothing moves: the gripper is looked at wherever it happens to be. A check that
    fails once may be a bad frame; failing `strikes` times in a row means the camera
    or the arm has moved, and the registration is marked not accepted — fail closed —
    with a note and a directive telling the operator to calibrate again.
    """
    from hub import directives, notes
    last_full = 0.0
    while True:
        # Every ten minutes: an accepted record that fails its physical checks is
        # withdrawn, whoever wrote it and however it got there (a refinement, a script
        # in someone's workspace). Fail closed, say why.
        try:
            for camera in configured_cameras():
                path = CALIBRATION / f"{camera}.json"
                if not path.is_file():
                    continue
                record = json.loads(path.read_text())
                if not record.get("accepted"):
                    continue
                if not record.get("approved_by") and not record.get("grandfathered"):
                    record.update(accepted=False, reason="withdrawn by the watcher: accepted without a person's approval",
                                  withdrawn_s=time.time())
                    path.write_text(json.dumps(record, indent=1) + "\n")
                    notes.post("calibration", f"[calibration] {camera} withdrawn: written as accepted without approval "
                                              f"(by {record.get('by')}, method '{(record.get('method') or '')[:60]}')")
                    continue
                live = robust_checks(camera)
                strikes_file = STATE_DIR / f"physical_strikes_{camera}.json"
                if "reason" in live or live["pass"]:
                    strikes_file.unlink(missing_ok=True)
                    continue
                # One bad reading is not a moved camera: a partly hidden tag gave its
                # face 38 degrees off on 10-19 07:01 and withdrew a good record. The
                # readings are medians over several frames, and it takes two failing
                # cycles in a row (ten minutes apart) to withdraw.
                n = (json.loads(strikes_file.read_text()).get("n", 0) if strikes_file.is_file() else 0) + 1
                strikes_file.write_text(json.dumps({"n": n, "last": live}))
                if n < 2:
                    print(json.dumps({"unix_s": round(time.time()), "physical_check_strike": {camera: live}}), flush=True)
                    continue
                strikes_file.unlink(missing_ok=True)
                for each in records(camera):            # the camera moved: so did its view of every arm
                    one = json.loads(each.read_text())
                    one.update(accepted=False, reason=f"withdrawn by the watcher: fails the physical checks {live}",
                               withdrawn_s=time.time(),
                               withdrawn_from={k: one.get(k) for k in ("method", "by", "created")})
                    each.write_text(json.dumps(one, indent=1) + "\n")
                notes.post("calibration", f"[calibration] {camera} withdrawn: its transform fails the physical checks "
                                          f"(table vs vertical {live.get('table_vs_vertical_deg')} deg). Written by {record.get('by')} "
                                          f"with method '{(record.get('method') or '')[:60]}'. A person is asked before it is "
                                          f"calibrated again (--allow {camera}); then, when the arm is free and the "
                                          f"bench is lit, the passing result is the record.")
                flag_recalibration(camera, f"physical checks failed: {live}")
                print(json.dumps({"unix_s": round(time.time()), "withdrawn_by_checks": {camera: live}}), flush=True)
        except Exception as exc:                        # noqa: BLE001
            print(json.dumps({"checks_error": str(exc)[:160]}), flush=True)
        try:
            recalibrate_flagged(arm_name)
        except Exception as exc:                        # noqa: BLE001
            print(json.dumps({"recalibrate_error": str(exc)[:160]}), flush=True)
        if time.time() - last_full < interval_h * 3600 - 60:
            time.sleep(600)
            continue
        last_full = time.time()
        try:
            state = json.loads(WATCH_STATE.read_text()) if WATCH_STATE.is_file() else {}
            accepted = [c for c in configured_cameras()
                        if (CALIBRATION / f"{c}.json").is_file()
                        and json.loads((CALIBRATION / f"{c}.json").read_text()).get("accepted")]
            results = check(arm_name, accepted) if accepted else {}
            for camera, result in results.items():
                if not result.get("checked"):
                    continue
                failed = not result["still_valid"]
                state[camera] = state.get(camera, 0) + 1 if failed else 0
                if state[camera] >= strikes:
                    path = CALIBRATION / f"{camera}.json"
                    record = json.loads(path.read_text())
                    record.update(accepted=False, reason=(
                        f"withdrawn {time.strftime('%Y-%m-%d %H:%M')}: the gripper was "
                        f"{result['error_m'] * 1000:.0f} mm from where the transform puts it, "
                        f"{state[camera]} checks in a row — the camera or the arm has moved"))
                    path.write_text(json.dumps(record, indent=1) + "\n")
                    message = (f"camera {camera}'s calibration was withdrawn (off by "
                               f"{result['error_m'] * 1000:.0f} mm, {state[camera]} checks in a row). "
                               f"Nothing will be placed from {camera} until it is calibrated again: the hub asks "
                               f"first (python3 hub/calibrate.py --allow {camera}), then does it when the arm is "
                               f"free and the bench is lit")
                    notes.post("calibration", f"[calibration withdrawn] {message}")
                    directives.post("calibration", message)
                    flag_recalibration(camera, message)
                    state[camera] = 0
            state["last_check_s"] = time.time()
            state["last_results"] = results
            WATCH_STATE.write_text(json.dumps(state, indent=1) + "\n")
            print(json.dumps({"unix_s": round(time.time()), "results": results}), flush=True)
        except Exception as exc:                        # noqa: BLE001 - keep watching
            print(json.dumps({"error": str(exc)[:200]}), flush=True)
        time.sleep(600)


def status(live: bool = True) -> dict:
    """Each configured camera: registered, refused (and why), or never calibrated.

    live=False leaves out the physical checks, which ask the arm for its vertical: the
    supervisor writes the robot facts before it has started the arm proxy, and waiting
    on an arm that is not up yet hung it at start (2026-10-21)."""
    out = {}
    for camera in configured_cameras():
        path = CALIBRATION / f"{camera}.json"
        if not path.is_file():
            out[camera] = {"state": "not calibrated"}
            continue
        record = json.loads(path.read_text())
        out[camera] = {"state": "registered" if record.get("accepted") else "refused",
                       "created": record.get("created"), "reason": record.get("reason"),
                       "method": (record.get("method") or "")[:80],
                       "validation_max_m": (record.get("validation") or {}).get("max_error_m")}
        if record.get("accepted") and live:
            try:
                checks = independent_checks(camera)
                out[camera]["independent_checks"] = checks
                if not checks["pass"] and "reason" not in checks:
                    out[camera]["state"] = "registered but failing its physical checks"
            except Exception as exc:                    # noqa: BLE001
                out[camera]["independent_checks"] = {"error": str(exc)[:120]}
        if pending_path(camera).is_file():
            pend = json.loads(pending_path(camera).read_text())
            out[camera]["awaiting_approval"] = {k: pend.get(k) for k in ("proposed", "proposed_by", "rms_m",
                                                                          "independent_checks", "overlay")}
        if record.get("accepted"):
            out[camera]["approved_by"] = record.get("approved_by") or ("grandfathered" if record.get("grandfathered") else None)
        arms = {}
        for arm_name, each in vision.calibrated_arms(camera).items():
            try:
                one = json.loads(each.read_text())
            except ValueError:
                continue
            arms[arm_name] = {"registered": bool(one.get("accepted")), "created": one.get("created"),
                              "rms_m": one.get("rms_m"), "file": str(each.relative_to(ROOT))}
        out[camera]["arm"] = record.get("arm")
        out[camera]["arms"] = arms
        perm = permission(camera)
        if perm:
            out[camera]["permission"] = {"asked": perm.get("asked"), "granted_by": perm.get("granted_by"),
                                         "why": (perm.get("why") or "")[:120],
                                         "candidate": perm.get("candidate")}
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arm", default="arm1")
    parser.add_argument("--cameras", nargs="+", default=None,
                        help="default: every configured camera")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--watch", action="store_true",
                        help="check on a schedule; withdraw a registration that keeps failing")
    parser.add_argument("--interval-h", type=float, default=6.0)
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--mount", action="store_true",
                        help="measure the gripper's rotation about the tool axis (open/close only)")
    parser.add_argument("--wrist-turns", type=float, nargs="+", default=[0.0, 0.5])
    parser.add_argument("--record", action="store_true", help="with --mount: write it to site/arms/<arm>.json")
    parser.add_argument("--allow", metavar="CAMERA",
                        help="a person allows calibrating the camera: the next passing run is the record")
    parser.add_argument("--decline", metavar="CAMERA", help="a person declines; the watcher stops asking")
    parser.add_argument("--approve", metavar="CAMERA", help="(older flow) a person approves a pending calibration")
    parser.add_argument("--reject", metavar="CAMERA", help="(older flow) a person rejects a pending calibration")
    parser.add_argument("--note", default="")
    parser.add_argument("--record-only", action="store_true",
                        help="move through the calibration poses and save every camera's images; detect nothing")
    parser.add_argument("--marks", type=Path, help="JSON {run_dir, marks: {camera: {pose: [u, v]}}}: fit a "
                                                   "recorded run from gripper positions marked on its images")
    parser.add_argument("--detector", action="store_true",
                        help="find the gripper with the SAM detector instead of marking it from the last calibration")
    parser.add_argument("--check-marked", action="store_true",
                        help="validate marked-run calibrations at held-out poses (moves the arm)")
    parser.add_argument("--when-light", action="store_true",
                        help="wait for daylight and a free arm, then calibrate")
    parser.add_argument("--refine", action="store_true",
                        help="tighten recorded calibrations without moving (table tilt, gripper surface)")
    args = parser.parse_args()
    cameras = args.cameras or configured_cameras()
    if args.status:
        print(json.dumps(status(), indent=2))
        return 0
    if args.marks:
        spec = json.loads(args.marks.read_text())
        print(json.dumps(fit_marked(Path(spec["run_dir"]), spec["marks"]), indent=2))
        return 0
    if args.check_marked:
        print(json.dumps(check_marked(args.arm, cameras), indent=2))
        return 0
    if args.mount:
        print(json.dumps(mount_rotation(args.arm, cameras[0] if cameras else "side",
                                        args.wrist_turns, args.record), indent=2))
        return 0
    if args.allow:
        print(json.dumps(allow(args.allow, identity.current_member() or "operator", args.note), indent=2))
        return 0
    if args.decline:
        print(json.dumps(decline(args.decline, identity.current_member() or "operator", args.note), indent=2))
        return 0
    if args.approve:
        print(json.dumps(approve(args.approve, identity.current_member() or "operator", args.note), indent=2))
        return 0
    if args.reject:
        print(json.dumps(reject(args.reject, identity.current_member() or "operator", args.note), indent=2))
        return 0
    if args.when_light:
        print(json.dumps(when_light(args.arm, cameras), indent=2))
        return 0
    if args.refine:
        print(json.dumps([refine(args.arm, c) for c in cameras
                          if (CALIBRATION / f"{c}.json").is_file()
                          and json.loads((CALIBRATION / f"{c}.json").read_text()).get("accepted")], indent=2))
        return 0
    if args.watch:
        watch(args.arm, args.interval_h)
        return 0
    if args.check:
        print(json.dumps(check(args.arm, cameras), indent=2))
        return 0
    # Started at the terminal by a person: that is the permission, given before the run.
    who = identity.current_member() or "operator"
    for camera in cameras:
        if not permission(camera).get("granted_by"):
            allow(camera, who, "started the run at the terminal", use_candidate=False)
    print(json.dumps(calibrate(args.arm, cameras, record_only=args.record_only, use_detector=args.detector), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
