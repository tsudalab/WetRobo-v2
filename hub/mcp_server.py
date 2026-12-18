"""The hub's MCP server: how a lab member's own Codex or ChatGPT reaches the arms.

Speaks MCP over stdio (JSON-RPC 2.0, one message per line). Every tool is a thin
wrapper over the deterministic parts — the lease table, the status files written by
`armd`, the frames published by `camd`, the notes board. The server itself decides
nothing; it refuses what the lease table refuses and reports what was measured.

Register it with Codex by adding to ~/.codex/config.toml:

    [mcp_servers.wetrobo]
    command = "/home/user/miniforge3/envs/robot-test/bin/python3"
    args = ["/home/user/src/google/wetrobo-hub/hub/mcp_server.py"]
"""
from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import armd, directives, leases, notes, registry  # noqa: E402

FRAMES = ROOT / "state" / "frames"
PROTOCOL = "2025-06-18"


# A member who comes in over SSH is pinned to a name by their key's forced command,
# which exports it here. Their agent cannot then claim to be somebody else: the
# name it passes is replaced by the one the key belongs to. Without the variable the
# caller is the person at this machine, and names itself.
from hub import identity as _identity  # noqa: E402
BOUND_MEMBER = _identity.current_member()


def _attach_turn(payload, who: str):
    """Tell someone in line, on whatever they call, that an arm is now theirs to take."""
    if not isinstance(payload, dict) or not who or who == "unnamed-agent":
        return payload
    try:
        status = leases.queue_status(viewer=who)
    except Exception:                                   # noqa: BLE001
        return payload
    turns = [{"arm": arm, "take_within_s": s["kept_for_s_left"]}
             for arm, s in status.items() if s["kept_for"] == who]
    if turns:
        payload = dict(payload)
        payload["your_turn"] = turns
        payload["your_turn_note"] = "an arm you were waiting for is free and kept for you: " \
                                    "call acquire_arm now"
    return payload


_LOADED: dict = {}


def _fresh(name: str):
    """A hub module, reloaded when its file changed: a session runs for days, and what the
    hub attaches to its results (chains, knowledge) should improve without a restart."""
    import importlib
    module = importlib.import_module(f"hub.{name}")
    try:
        mtime = Path(module.__file__).stat().st_mtime
        if _LOADED.setdefault(name, mtime) != mtime:
            module = importlib.reload(module)
            _LOADED[name] = mtime
    except OSError:
        pass
    return module


def _holder(args: dict) -> str:
    """Who is asking — the key's member when there is one, the caller's word otherwise."""
    if BOUND_MEMBER:
        return BOUND_MEMBER
    who = (args.get("agent") or "").strip()
    return who or "unnamed-agent"


def _is_operator() -> bool:
    """Someone at this machine rather than a member who came in with a key."""
    return not BOUND_MEMBER


def tool_list_arms(args: dict) -> dict:
    profiles = {a["name"]: a for a in registry.arms()}
    out = []
    for name, profile in profiles.items():
        path = ROOT / "state" / f"{name}.json"
        status = json.loads(path.read_text()) if path.is_file() else {}
        age = time.time() - status.get("unix_s", 0) if status.get("unix_s") else None
        lease = leases.all_leases().get(name)
        out.append({
            "arm": name,
            "label": profile.get("label", ""),
            "table": profile.get("table"),
            "available": bool(status.get("reachable") and not lease),
            "held_by": lease["holder"] if lease else None,
            "purpose": lease.get("purpose") if lease else None,
            "frees_in_s": round(lease["ttl_s"] - (time.time() - lease["renewed_s"]), 1)
                           if lease else None,
            "reachable": bool(status.get("reachable")),
            "gripper": status.get("gripper_state"),
            "status_age_s": round(age, 1) if age is not None else None,
            "error": status.get("error"),
            "cameras": [c["name"] for c in registry.published_cameras()
                        if c["udid"] in profile.get("cameras", []) and c["name"] in registry.live_camera_names()],
        })
    return {"arms": out, "tables": registry.tables(),
            "tables_note": "acquire_table takes every arm on one table at once, so two people can "
                           "work at the same time, one table each"}


# Arms this server process has already reset. One MCP server lives as long as one
# agent session, so "not in here" means a new session — and a new session starts
# from zero, whoever had the arm last and wherever it is (the person who runs this
# bench decided so: zero clears the joints' accumulated error, 2026-10-16; and from
# 2026-11-24 the session starts there, folded on the stops, without going on to home).
_RESET_THIS_SESSION: set[str] = set()
_ARMS_THIS_SESSION: set[str] = set()      # the arms this session leased: its outcome is theirs (two sessions of one
#                                           member on the two tables at once: 2026-12-08, hub/videos.py)


def _arm_handover(arm: str, profile: dict, me: str) -> dict:
    """Where the arm was left and by whom, and whether the hub resets it now.

    A new session always starts from zero. Within a session, the hub resets again only
    when someone else left the arm away from zero; a member continuing their own work a
    minute later carries on from where they were.
    """
    out = {"new_session": arm not in _RESET_THIS_SESSION}
    try:
        status = json.loads((ROOT / "state" / f"{arm}.json").read_text())
        q = status.get("q_rad")
        zero = profile.get("zero_q_rad")
        if q and zero:
            driven = [i for i in profile.get("driven_joints", list(range(len(zero))))
                      if i not in profile.get("pose_preserve_joints", [])]   # joints zero leaves alone
            off = max(abs(q[i] - zero[i]) for i in driven)
            out["at_zero_pose"] = bool(off < 0.08)
            out["from_zero_rad"] = round(off, 3)
        out["gripper_ratio"] = status.get("gripper_ratio")
    except (OSError, ValueError):
        pass
    try:
        conn = leases.connect()
        row = conn.execute("SELECT holder, unix_s, kind FROM events WHERE arm=? AND kind IN "
                           "('release','acquire') AND holder!=? ORDER BY id DESC LIMIT 1",
                           (arm, me)).fetchone()
        conn.close()
        if row:
            out["previously_used_by"] = row[0]
            out["previous_use_ended_min_ago"] = round((time.time() - row[1]) / 60)
    except Exception:                                   # noqa: BLE001
        pass
    someone_else = out.get("previously_used_by") not in (None, me)
    out["reset_needed"] = bool(out["new_session"] or (out.get("at_zero_pose") is False and someone_else))
    if out["new_session"]:
        out["advice"] = ("a new session starts from zero: the hub folds the arm onto its stops before handing "
                         "it to you; go_home() (or go_zero(): zero, then home) when your task needs the working pose")
    elif out["reset_needed"]:
        out["advice"] = "someone else left it here: the hub folds it to zero before you start"
    elif out.get("at_zero_pose") is False:
        out["advice"] = ("not at zero; to_zero() if you are starting a task you mean to reproduce — "
                         "continuing your own work, you may carry on")
    else:
        out["advice"] = "at zero"
    return out


def _reset_arm(arm: str, token: str) -> dict:
    """Zero — deterministic, so a session never starts from someone else's pose."""
    from hub.motion import Arm, MotionRefused
    try:
        result = Arm(arm, token=token).to_zero()
        return {"done": True, "at_zero": result["at_zero"],
                "worst_joint_error_rad": result["worst_joint_error_rad"]}
    except (MotionRefused, RuntimeError) as exc:
        return {"done": False, "error": str(exc)[:200],
                "note": "the arm is leased to you but was not reset; look before you move it"}


def tool_acquire_arm(args: dict) -> dict:
    if not leases.required():
        return {"arm": args["arm"], "leased": True, "token": "", "leases_used": False, "note": "this bench has one robot and uses no leases: the arm is yours to move now"}
    profile = {a["name"]: a for a in registry.arms()}.get(args["arm"])
    if not profile:
        raise KeyError(f"no arm called {args['arm']}")
    if profile.get("_status", "").startswith("placeholder"):
        raise RuntimeError(f"{args['arm']} is not installed yet; list_arms shows the "
                           f"ones that are")
    try:
        lease = leases.acquire(args["arm"], _holder(args), args.get("purpose", ""),
                               float(args.get("ttl_s", 900)), wait=args.get("wait", True))
    except leases.NotShared as refused:                 # where the work lives, not who holds the arm
        return {"leased": False, **refused.info}
    except leases.ArmBusy as busy:
        # Busy is not an error: the caller is in line and will be told on every hub
        # result when the arm is theirs.
        return {"leased": False, **busy.info, "message": str(busy),
                "what_happens_next": "you are in line" if "position" in busy.info else
                "not queued (wait=false)",
                "note": f"when it is your turn, every hub result carries your_turn; then call "
                        f"acquire_arm again within {leases.OFFER_S / 60:.0f} minutes, or the "
                        f"arm goes to the next in line. leave_queue if you stop wanting it."}
    # Saved for the holder, so their own scripts present it without being handed it.
    from hub import identity
    identity.save_token(args["arm"], lease["token"], BOUND_MEMBER or _holder(args))
    _ARMS_THIS_SESSION.add(args["arm"])
    state = _arm_handover(args["arm"], profile, _holder(args))
    if state.get("reset_needed") and args.get("reset", True):
        state["reset"] = _reset_arm(args["arm"], lease["token"])
        if state["reset"].get("done"):
            _RESET_THIS_SESSION.add(args["arm"])
    return {"leased": True, "arm": lease["arm"], "token": lease["token"], "ttl_s": lease["ttl_s"],
            "arm_state": state, **_fallen_on(profile.get("table")), **_not_ready(args["arm"], _holder(args)),
            "max_hold_h": leases.MAX_HOLD_S / 3600,
            "note": "renew before the ttl runs out, or the arm frees itself; your scripts on "
                    "this machine pick the token up on their own. Past the maximum hold, "
                    "renewal is refused while someone is waiting."}


def _not_ready(arm: str, holder: str) -> dict:
    """What the lab's units need of this arm and do not find (hub/readiness.py): told at the moment the arm is
    taken, where on 2026-12-07 it was found at the cap stroke, an hour in. A list; nothing is refused."""
    try:
        from hub import readiness
        return readiness.for_agent(arm, BOUND_MEMBER or holder)
    except Exception:                                   # noqa: BLE001 - never in the way of a lease
        return {}


def _fallen_on(table) -> dict:
    """What lies fallen on this table (hub/fallen.py), for the agent about to work there."""
    try:
        from hub import fallen
        rows = fallen.items(table or None)
    except Exception:                                   # noqa: BLE001 - never in the way of a lease
        return {}
    return {"fallen_here": rows, "fallen_note": "listed on the monitor as needing a person: if you put one back, "
            "clear_fallen it; report_fallen only what no arm can pick up again (floor, out of reach or view)"} \
        if rows else {}


def _table_arms(table: str) -> list[str]:
    arms = registry.tables().get(table)
    if not arms:
        raise KeyError(f"no table called {table!r}; tables here: {sorted(registry.tables())} (list_arms shows them)")
    return arms


def tool_acquire_table(args: dict) -> dict:
    """Borrow a whole table: every arm on it, or none (operator, firstbench, 2026-12-01). The arms are
    then ordinary leases — each is handed over (and folded to zero) exactly as acquire_arm does."""
    if not leases.required():
        return {"table": args["table"], "leased": True, "leases_used": False,
                "note": "this bench has one robot and uses no leases: it is yours to move now"}
    arms = _table_arms(args["table"])
    profiles = {a["name"]: a for a in registry.arms()}
    try:
        got = leases.acquire_table(args["table"], arms, _holder(args), args.get("purpose", ""),
                                   float(args.get("ttl_s", 900)), wait=args.get("wait", True))
    except leases.NotShared as refused:                 # where the work lives, not who holds the arm
        return {"leased": False, **refused.info}
    except leases.ArmBusy as busy:
        return {"leased": False, **busy.info, "message": str(busy),
                "what_happens_next": "you are in line for the arms in the way" if "position" in busy.info else
                "not queued",
                "note": f"nothing was taken: a table is all of its arms or none. When an arm is yours "
                        f"to take, every hub result carries your_turn; call acquire_table again within "
                        f"{leases.OFFER_S / 60:.0f} minutes. leave_queue (per arm) if you stop wanting it."}
    from hub import identity
    out = {"leased": True, "table": args["table"], "arms": {}, "max_hold_h": leases.MAX_HOLD_S / 3600}
    for arm in arms:
        lease = got["arms"][arm]
        identity.save_token(arm, lease["token"], BOUND_MEMBER or _holder(args))
        # The outcome is these arms' too. Without this, two Codex runs that borrowed the right table
        # (2026-12-10) reported no arms. The video maker then took the left table's bench lease of the
        # same minutes, and drew a right-table failure from the left table's cameras.
        _ARMS_THIS_SESSION.add(arm)
        state = _arm_handover(arm, profiles[arm], _holder(args))
        if state.get("reset_needed") and args.get("reset", True):
            state["reset"] = _reset_arm(arm, lease["token"])
            if state["reset"].get("done"):
                _RESET_THIS_SESSION.add(arm)
        out["arms"][arm] = {"token": lease["token"], "ttl_s": lease["ttl_s"], "arm_state": state,
                            **_not_ready(arm, _holder(args))}
    out.update(_fallen_on(args["table"]))
    out["note"] = ("the table is yours: every arm on it is leased to you. renew_table before the ttl runs "
                   "out and release_table when you are done; your scripts on this machine pick the tokens "
                   "up on their own. Past the maximum hold, renewal is refused while someone is waiting.")
    return out


def _own_token(arm: str, args: dict) -> str | None:
    from hub import identity
    return (args.get("tokens") or {}).get(arm) or identity.load_token(arm, BOUND_MEMBER or _holder(args))


def tool_renew_table(args: dict) -> dict:
    """Keep every lease of a borrowed table alive (tokens: the ones acquire_table saved for you)."""
    if not leases.required():
        return {"table": args["table"], "renewed": True, "leases_used": False}
    out = {}
    for arm in _table_arms(args["table"]):
        token = _own_token(arm, args)
        try:
            if not token:
                raise RuntimeError(f"no token of yours for {arm}")
            out[arm] = {"renewed": True, "ttl_s": leases.renew(arm, token)["ttl_s"]}
        except RuntimeError as exc:
            out[arm] = {"renewed": False, "error": str(exc)[:240]}
    return {"table": args["table"], "renewed": all(a["renewed"] for a in out.values()), "arms": out}


def tool_release_table(args: dict) -> dict:
    """Give a borrowed table back: release_arm for each of its arms that you hold."""
    if not leases.required():
        return {"table": args["table"], "released": True, "leases_used": False}
    out = {}
    for arm in _table_arms(args["table"]):
        token = _own_token(arm, args)
        if not token:
            out[arm] = {"released": False, "note": "you hold no lease on it"}
            continue
        try:
            out[arm] = tool_release_arm({**{k: v for k, v in args.items() if k in ("agent",)},
                                         "arm": arm, "token": token})
        except RuntimeError as exc:
            out[arm] = {"released": False, "error": str(exc)[:240]}
    return {"table": args["table"], "released": all(a.get("released") for a in out.values()), "arms": out}


def tool_archive_list(args: dict) -> dict:
    """What the lab's archive holds of the caller's own workspace (or of the bench's records)."""
    from hub import archive
    return archive.list_archived(_holder(args), args.get("path", ""), args.get("whose", ""),
                                 bool(args.get("recursive")), float(args.get("wait_s", 120)))


def tool_archive_fetch(args: dict) -> dict:
    """Bring the caller's own files or folders back from the archive into their workspace."""
    from hub import archive, workspace
    member = _holder(args)
    return archive.fetch(member, list(args.get("paths", [])), Path(workspace.workspace_dir(member)),
                         args.get("whose", ""), float(args.get("wait_s", 240)), args.get("request_id", ""))


def tool_renew_arm(args: dict) -> dict:
    if not leases.required():
        return {"arm": args["arm"], "leased": True, "token": "", "leases_used": False, "note": "this bench has one robot and uses no leases: the arm is yours to move now"}
    lease = leases.renew(args["arm"], args["token"])
    return {"arm": lease["arm"], "renewed": True, "ttl_s": lease["ttl_s"]}


def tool_release_arm(args: dict) -> dict:
    """Give the arm back — and keep whatever was written while holding it.

    Work that only exists as uncommitted edits is work that is one mistake from
    gone. Releasing commits it to that member's own branch, where nobody else sees
    it until they submit, so nothing has to be remembered or sent anywhere.

    Reuse audit 2026-10-28: find_api(calls=['release_arm', 'find_api'])
    returned no composition. Optional find_api_query calls the existing search
    after release and returns both receipts; no lease logic is copied. Search
    failure cannot hide a completed release or cause a release retry.
    """
    if not leases.required():
        return {"arm": args["arm"], "released": True, "leases_used": False}
    from hub import workspace
    kept = None
    member = args.get("agent", "")
    # Saving the work is a courtesy; giving the arm back is not optional. A save that
    # fails — a workspace this process cannot read, a git error — used to fail the
    # whole call and leave the arm leased to someone who was done with it.
    try:
        path = workspace.workspace_dir(member) if member else None
        if path and path.is_dir():
            dirty = workspace.git(["status", "--porcelain"], path, check=False).stdout.strip()
            if dirty:
                workspace.git(["add", "-A"], path, check=False)
                workspace.git(["commit", "-m", f"{member}: work in progress (auto-saved on "
                                               f"release)"], path, check=False)
                kept = {"files": len(dirty.splitlines()),
                        "note": "committed to your branch; still private until submit_work"}
    except OSError as exc:
        kept = {"saved": False, "error": f"could not auto-save your work: {exc}"}
    result = _release_arm(args)
    if kept:
        result["kept_your_work"] = kept
    # What is finished in the workspace (a SKILL.md or tests) goes into the lab's common tree now; the rest
    # stays readable and findable in the workspace (hub/commontree.py). Never a reason to keep the arm.
    try:
        if member:
            from hub import promote
            shared = promote.offer_changed(member)
            if shared.get("offered") or shared.get("differs_from_common") or shared.get("held_until_it_has_worked"):
                result["shared_with_the_lab"] = shared
            from hub import commontree, workspace as _workspace
            _ws = _workspace.workspace_dir(member)
            if _workspace.own_account(member) and commontree.outside_areas(_ws):   # work that lies in no unit:
                # the hub files it as one and shares it (hub/promote.py sweep); say under which name
                result.setdefault("shared_with_the_lab", {})["outside_the_areas"] = \
                    commontree.outside_note(_ws).strip()
    except Exception as exc:                            # noqa: BLE001
        result["shared_with_the_lab"] = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    if args.get("find_api_query") is not None:
        try:
            result["api_search"] = tool_find_api({
                "query": args["find_api_query"],
                "limit": args.get("find_api_limit", 12),
            })
        except Exception as exc:
            result["api_search_error"] = f"{type(exc).__name__}: {exc}"
    return result


def _release_arm(args: dict) -> dict:
    # Without a token, release would free whoever holds the arm. Only the operator
    # may do that, and it is recorded as a forced release.
    token = args.get("token")
    if not token:
        if not _is_operator():
            raise PermissionError("release_arm needs the token from acquire_arm; you can "
                                  "only give back an arm you hold")
        released = leases.release(args["arm"], force_by=_holder(args))
        return {"arm": args["arm"], "released": released, "forced": True}
    released = leases.release(args["arm"], token)
    from hub import identity
    identity.forget_token(args["arm"], BOUND_MEMBER or _holder(args))
    return {"arm": args["arm"], "released": released}


def tool_stop_arm(args: dict) -> dict:
    """Hold the arm where it is. Open to everyone — no lease, no token.

    This goes through the proxy's own stop, which the proxy executes itself. It
    used to send ordinary motion calls, which the lease check rightly refused, so
    the one tool that must always work did not work for anyone without a lease.
    """
    from hub import armclient, lessons
    held = armclient.stop(args["arm"], f"{_holder(args)}: {args.get('reason', '')}".strip())
    lessons.record(_holder(args), "arm stopped", args.get("reason", "") or "no reason given",
                   arm=args["arm"])
    # A stop is usually a moment something went wrong: keep the minute before it on video.
    from hub import clips
    clip = clips.request(clips.guess_kind(args.get("reason", "")), args.get("reason", ""),
                         _holder(args), args["arm"], source="stop_arm")
    return {"arm": args["arm"], "stopped": True, "proxy_reply": held, "clip": clip["clip"]}


def tool_mark_event(args: dict) -> dict:
    """Keep the last minute of every camera as a labelled clip: the moment something happened."""
    from hub import clips
    return clips.request(args["kind"], args.get("note", ""), _holder(args), args.get("arm", ""),
                         source="mark", task=args.get("task", ""))


def _reading_arm(name: str):
    from hub.motion import Arm
    return Arm(name)


def tool_robot_facts(args: dict) -> dict:
    """This robot's recorded values: site, arms (gripper, frame, limits), cameras, calibration."""
    from hub import workspace
    return workspace.robot_data()


def tool_grasp_target(args: dict) -> dict:
    """Where the flange must go so the middle of the finger pads lands on a point."""
    from hub import clearance
    arm = _reading_arm(args["arm"])
    if args.get("point_m"):
        return clearance.grasp_target(arm, args["point_m"])
    return clearance.jaw_point(arm)


def tool_clearance(args: dict) -> dict:
    from hub import clearance
    return clearance.clearance_now(_reading_arm(args["arm"]), args.get("camera", "side"))


def tool_calibration_status(args: dict) -> dict:
    from hub import calibrate
    return calibrate.status()














def tool_calibrate_camera(args: dict) -> dict:
    """Register (or re-register) cameras to the arm. Moves the arm a few cm; uses your lease.

    A person is asked before the arm moves to calibrate (2026-10-24): an agent's call
    posts the question and moves nothing; a person's call (at this machine, or
    i_am_a_person=true on their yes) is the permission, and the passing run is the record."""
    from hub import calibrate
    cameras = list(args.get("cameras") or calibrate.configured_cameras())
    who = _holder(args)
    person = _is_operator() or bool(args.get("i_am_a_person"))
    asked = {}
    for camera in cameras:
        if calibrate.permission(camera).get("granted_by"):
            continue
        if person:
            calibrate.allow(camera, who, "asked for the run", use_candidate=False)
        else:
            asked[camera] = calibrate.ask_permission(camera, f"{who} asked to calibrate it", args["arm"])
    if asked:
        return {"calibrated": [], "asked": asked,
                "note": "nothing moved: a person is asked before a camera is calibrated. Tell them why it is "
                        "needed; they allow it with allow_calibration (i_am_a_person=true on their yes) or "
                        "python3 hub/calibrate.py --allow <camera>, then call calibrate_camera again."}
    return calibrate.calibrate(args["arm"], cameras)


def tool_recover_joint_bounds(args: dict) -> dict:
    """Bring joints that settled just outside the model's range back inside; only those joints, only inward."""
    from hub.motion import Arm
    arm = Arm(args["arm"], token=args.get("token"))
    return arm.recover_joint_bounds(float(args.get("margin_rad", 0.03)))


def tool_request_promotion(args: dict) -> dict:
    """Ask for paths of your workspace's current commit to go into the lab's common tree (the hub's api/) (taken in at once)."""
    from hub import promote
    return promote.request(_holder(args), list(args["paths"]), args["summary"], args.get("evidence", ""),
                           start_here=args.get("start_here") or None)


def tool_approve_promotion(args: dict) -> dict:
    """A person's decision: bring a requested promotion into the lab's common tree (the hub's api/), or reject it."""
    from hub import promote
    if not _is_operator() and not args.get("i_am_a_person"):
        raise PermissionError("approving a promotion is a person's decision: pass i_am_a_person=true only when "
                              "the person said so")
    if args.get("reject"):
        return promote.reject(args["id"], _holder(args), args.get("note", ""))
    return promote.approve(args["id"], _holder(args), args.get("note", ""))


def tool_promotions(args: dict) -> dict:
    from hub import promote
    return {"requests": promote.listing(args.get("status"))}


def tool_report_success(args: dict) -> dict:
    """When the person confirms something worked: its pictures and a summary to the lab's Slack channel."""
    from hub import notes, slackpost
    images = []
    for item in args.get("images") or []:
        path = Path(item)
        if not path.is_absolute():
            path = ANALYSIS / _holder(args) / item if (ANALYSIS / _holder(args) / item).is_file() else ROOT / item
        images.append(path)
    if not images:
        images = sorted((ANALYSIS / _holder(args)).glob("*.jpg"), key=lambda p: p.stat().st_mtime)[-2:] \
            if (ANALYSIS / _holder(args)).is_dir() else []
    result = slackpost.success(_holder(args), args["task"], args["summary"], images)
    notes.post(_holder(args), f"[success] {args['task']}: {args['summary'][:200]}")
    return {**result, "images_sent": [str(p) for p in images]}


def tool_report_outcome(args: dict) -> dict:
    """End every task with this: what happened, how it was verified, and what you would
    tell the next agent (hindsight). The review turns hindsight into the lab's rules."""
    import time as _t
    outcome = args["outcome"]
    if outcome not in ("success", "partial", "fail", "gave_up"):
        raise ValueError("outcome is success, partial, fail or gave_up")
    hindsight = (args.get("hindsight") or "").strip()
    if len(hindsight) < 40:
        raise ValueError("hindsight is required: the measured facts and the rule you would give the next agent "
                         "(heights that worked, gripper stop widths, what each camera showed, what wasted turns)")
    verified = args.get("verified_by", "claim")
    rec = {"unix_s": _t.time(), "member": _holder(args), "task": args["task"], "outcome": outcome,
           "verified_by": verified, "summary": args.get("summary", ""), "hindsight": hindsight,
           "images": args.get("images") or [], **({"arms": sorted(_ARMS_THIS_SESSION)} if _ARMS_THIS_SESSION else {})}
    path = ROOT / "state" / "outcomes.jsonl"
    with path.open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    notes.post(_holder(args), f"[outcome] {args['task']}: {outcome} (verified by {verified}) — {args.get('summary', '')[:160]}")
    units = []
    for row in args.get("units") or []:                 # each unit's own result, apart from the task's (hub/reflect.py)
        try:
            from hub import reflect
            units.append(reflect.note_unit_result(row.get("unit", ""), row.get("result", ""), _holder(args),
                                                  row.get("note", ""), task=args["task"], arm=row.get("arm", "")))
        except Exception as exc:                        # noqa: BLE001 - the outcome is recorded whatever a row says
            units.append({"recorded": False, "unit": row.get("unit"), "error": f"{type(exc).__name__}: {exc}"[:200]})
    note = None
    if outcome == "success" and verified == "claim":
        note = ("recorded as a claim: agents' 'done' was right 41-71% of the time in a public benchmark (WetLabs, "
                "2026). Check the end state against the task's own rule in a fresh image, or ask the person.")
    return {"recorded": True, **({"note": note} if note else {}), **({"units": units} if units else {})}


def tool_unit_result(args: dict) -> dict:
    """One unit's own step worked or failed on the bench, whatever becomes of the task (hub/reflect.py)."""
    from hub import reflect
    return reflect.note_unit_result(args["unit"], args["result"], _holder(args), args.get("note", ""),
                                    task=args.get("task", ""), arm=args.get("arm", ""))


def tool_report_fallen(args: dict) -> dict:
    """Something fell, was dropped or knocked over and is not back where it belongs: it shows on the bench's
    monitor until it is put back (operator, 2026-12-07)."""
    from hub import fallen
    return fallen.add(args["what"], args.get("where", ""), args.get("table", ""), _holder(args), source="agent",
                      image=args.get("image", ""), arm=args.get("arm", ""), note=args.get("note", ""))


def tool_clear_fallen(args: dict) -> dict:
    from hub import fallen
    return {"cleared": fallen.clear(args["id"], _holder(args), args.get("how") or "put back")}


def tool_fallen(args: dict) -> dict:
    from hub import fallen
    return {"fallen": fallen.items(args.get("table") or None)}


def tool_digest(args: dict) -> dict:
    """What changed at the bench in the last day (approvals waiting, new skills, trials, decisions)."""
    from hub import digest
    return {"digest": digest.build(float(args.get("hours", 24)))}


def tool_allow_calibration(args: dict) -> dict:
    """A person allows (or declines) calibrating a camera, before it starts."""
    from hub import calibrate
    if not _is_operator() and not args.get("i_am_a_person"):
        raise PermissionError("allowing a calibration is a person's decision: pass i_am_a_person=true only when "
                              "the person at the bench said yes")
    if args.get("decline"):
        return calibrate.decline(args["camera"], _holder(args), args.get("note", ""))
    return calibrate.allow(args["camera"], _holder(args), args.get("note", ""))


def tool_approve_calibration(args: dict) -> dict:
    """Approve or reject the pending calibration of a camera — a person's decision (older flow)."""
    from hub import calibrate
    if not _is_operator() and not args.get("i_am_a_person"):
        raise PermissionError("approving a calibration is a person's decision: pass i_am_a_person=true only when "
                              "the person at the bench looked at the overlay and said so")
    if args.get("reject"):
        return calibrate.reject(args["camera"], _holder(args), args.get("note", ""))
    return calibrate.approve(args["camera"], _holder(args), args.get("note", ""))


def tool_calibrate_mount(args: dict) -> dict:
    """Measure how the gripper sits about the tool axis; opens and closes it in view."""
    from hub import calibrate
    return calibrate.mount_rotation(args["arm"], args.get("camera", "side"),
                                    tuple(args.get("wrist_turns_rad") or [0.0, 0.5]),
                                    bool(args.get("record", True)))


def tool_gripper_overlay(args: dict) -> dict:
    """The collision model drawn on the camera image: check a refusal by eye."""
    from hub import clearance
    from hub.segment import _jpeg
    camera = args.get("camera", "side")
    image = clearance.overlay(_reading_arm(args["arm"]), camera,
                              tuple(args.get("rotations_deg") or [0]))
    return _image_result({"camera": camera, "rotations_deg": args.get("rotations_deg") or [0],
                          "note": "red: housing; green: fingers at their measured opening. If the "
                                  "model is turned about the tool axis against the real gripper, the "
                                  "mounting angle is off (calibrate_mount, record=true). If it is shifted "
                                  "or tilted, the camera calibration is: check calibration_status and ask "
                                  "the person; do not correct the transform yourself"}, _jpeg(image))


def tool_check_path(args: dict) -> dict:
    from hub import clearance
    return clearance.check_path(_reading_arm(args["arm"]), args["waypoints_m"],
                                margin_m=args.get("margin_m", clearance.DEFAULT_MARGIN_M),
                                camera=args.get("camera", "side"), ignore=args.get("ignore"),
                                final_ignore=args.get("final_ignore"))


def tool_arm_status(args: dict) -> dict:
    """The arm's published state, which armd refreshes every second.

    Reading the arm itself costs a quarter of a second of RPC, and an agent asking
    "where is it" almost never needs a reading newer than the one armd just took.
    `fresh` forces the live read for the rare case that does.
    """
    name = args["arm"]
    if not args.get("fresh"):
        path = ROOT / "state" / f"{name}.json"
        if path.is_file():
            status = json.loads(path.read_text())
            status["age_s"] = round(time.time() - status.get("unix_s", 0), 2)
            status["source"] = "armd (published)"
            return status
    profiles = {a["name"]: a for a in registry.arms()}
    status = armd.read_arm(profiles[name])
    status["source"] = "live read"
    return status


def tool_capture(args: dict) -> dict:
    """The newest published frame for a camera. Reads the broker's file, so it never
    takes the device away from anyone."""
    name = args["camera"]
    meta_path, jpg_path = FRAMES / f"{name}.json", FRAMES / f"{name}.jpg"
    if not meta_path.is_file():
        raise RuntimeError(f"no broker output for camera {name}; is camd running for it?")
    meta = json.loads(meta_path.read_text())
    meta["age_s"] = round(time.time() - meta.get("unix_s", 0), 2)
    if meta.get("error"):
        return meta
    if args.get("include_image", True) and jpg_path.is_file():
        meta["image_base64"] = base64.b64encode(jpg_path.read_bytes()).decode()
        meta["image_mime"] = "image/jpeg"
    meta["depth_npy_path"] = str(FRAMES / f"{name}.depth.npy")
    return meta


def tool_snapshot_all(args: dict) -> dict:
    """One call returns all task views as one image, retaining raw evidence."""
    from hub.multiview import snapshot_all
    result = snapshot_all(arm=args.get('arm'), cameras=args.get('cameras'),
                          regions=args.get('regions'), member=_holder(args))
    if args.get('include_image', True):
        result['image_base64'] = base64.b64encode(Path(result['snapshot']['image']).read_bytes()).decode()
        result['image_mime'] = 'image/png'
        # each hand's own view whole, before the sheet that shrinks it (operator, 2026-12-07: "make sure the wrist
        # cameras are looked at")
        result['images_before'] = [_jpeg_b64(path) for path in (result.get('wrist_views') or {}).values()]
        result['images_before'] += _depth_views(result, [f['camera'] for f in result.get('frames') or []])
    return result


def _depth_views(payload: dict, cameras: list[str]) -> list[str]:
    """The depth pictures of these cameras on one sheet (see/multiview_snapshot depth_sheet), for the cameras that
    measure depth. Operator, 2026-12-16: with the pictures of all cameras, the depth of each that has it."""
    if not cameras or registry.site().get("table_views_with_pictures") is False:
        return []
    try:
        unit = str(Path(__file__).resolve().parent.parent / "api" / "see" / "multiview_snapshot")
        if unit not in sys.path:
            sys.path.insert(0, unit)
        import table_sheet
        jpeg, got = table_sheet.depth_sheet(cameras[0], cameras=cameras)
        if not jpeg:
            return []
        payload["depth_views"] = {**got, "note": "the picture just before the sheet: the depth picture of each of "
                                  "these cameras that measures depth (near red, far blue over the span given in "
                                  "metres, black none). A clear thing shows the table behind it"}
        return [base64.b64encode(jpeg).decode()]
    except Exception:                                    # noqa: BLE001 - the depth sheet never costs the pictures
        return []


def _jpeg_b64(path, width: int = 1280) -> str:
    from io import BytesIO
    from PIL import Image
    image = Image.open(path).convert('RGB')
    if image.width > width:
        image = image.resize((width, round(image.height*width/image.width)))
    buf = BytesIO()
    image.save(buf, 'JPEG', quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def tool_measure(args: dict) -> dict:
    """Depth from the newest frame, at a pixel or over a box, in metres.

    The depth array stays here and is read here: it is 256x192 or 640x480 of float
    metres, it pairs with one particular frame, and nothing is gained by moving it.
    What comes back is a measurement, in the camera's own frame — which is not the
    robot's. Turning one into the other needs the registered camera-to-robot
    transform, and without that this number cannot place anything for the arm.
    """
    import numpy as np
    name = args["camera"]
    depth_path = FRAMES / f"{name}.depth.npy"
    if not depth_path.is_file():
        raise RuntimeError(f"no depth published for {name}")
    depth = np.load(depth_path)
    meta = json.loads((FRAMES / f"{name}.json").read_text())

    height, width = depth.shape[:2]
    if "u" in args and "v" in args:
        u = int(np.clip(int(args["u"]), 0, width - 1))
        v = int(np.clip(int(args["v"]), 0, height - 1))
        half = int(args.get("window", 2))
        patch = depth[max(0, v - half):v + half + 1, max(0, u - half):u + half + 1]
        region = {"pixel": [u, v], "window": 2 * half + 1}
    else:
        box = args.get("box") or [0, 0, width - 1, height - 1]
        u0, v0, u1, v1 = (int(b) for b in box)
        patch = depth[max(0, v0):v1 + 1, max(0, u0):u1 + 1]
        region = {"box": [u0, v0, u1, v1]}

    valid = patch[np.isfinite(patch) & (patch > 0)]
    return {"camera": name, "depth_shape": [height, width], **region,
            "age_s": round(time.time() - meta.get("unix_s", 0), 2),
            "valid_fraction": round(float(valid.size / patch.size), 3) if patch.size else 0.0,
            "median_m": round(float(np.median(valid)), 4) if valid.size else None,
            "min_m": round(float(valid.min()), 4) if valid.size else None,
            "max_m": round(float(valid.max()), 4) if valid.size else None,
            "frame": "camera, not robot — placing anything for the arm needs the "
                     "registered camera-to-robot transform",
            "note": "transparent glassware drops depth; a low valid_fraction over a "
                    "flask is the sensor, not your box"}


# ---- analysis: the frame agents pick points on, and what can be measured -------
def _pixel(frame, point) -> tuple[float, float]:
    """Accept analysis-frame pixels, or 0-1 fractions of the width and height.

    Fractions cannot be confused by image size. Pixels must be on the analysis frame
    (from look), never on capture's picture, which may be shrunk and rotated.
    """
    u, v = float(point[0]), float(point[1])
    h, w = frame.rgb.shape[:2]
    if 0.0 <= u <= 1.0 and 0.0 <= v <= 1.0:
        return u * (w - 1), v * (h - 1)
    if not (0 <= u < w and 0 <= v < h):
        raise ValueError(f"point {point} is outside the {w}x{h} analysis frame; use look "
                         f"to see that frame, or give fractions 0-1")
    return u, v


ANALYSIS = ROOT / "state" / "analysis"


def _image_result(payload: dict, jpeg: bytes, keep: int = 200) -> dict:
    """Return the picture to the agent, and keep a copy where people can see it.

    A member at an SSH prompt cannot see images; the monitor page shows these, newest
    first, so they can check what their agent looked at when it decided.
    """
    payload["image_base64"] = base64.b64encode(jpeg).decode()
    payload["image_mime"] = "image/jpeg"
    try:
        who = (BOUND_MEMBER or "operator").replace("/", "_")
        folder = ANALYSIS / who
        folder.mkdir(parents=True, exist_ok=True)
        tool = sys._getframe(1).f_code.co_name.replace("tool_", "")
        name = f"{time.strftime('%Y%m%d-%H%M%S')}-{tool}-{payload.get('camera', '')}.jpg"
        (folder / name).write_bytes(jpeg)
        for old in sorted(folder.glob("*.jpg"))[:-keep]:
            old.unlink(missing_ok=True)
        payload["viewable_at"] = f"{registry.MONITOR_URL}/analysis/{who}"
    except OSError:
        pass
    return payload


def _table_views(payload: dict, args: dict) -> list[str]:
    """With a picture from one camera, the other cameras of that table on one small sheet (see/multiview_snapshot
    table_sheet). Operator, 2026-12-16: the cameras that could be used were often not used; every picture taken
    comes with all the pictures of its table. table_views=false in the call, or "table_views_with_pictures": false
    in the site's settings, leaves it out (a small local model pays for every picture)."""
    camera = args.get("camera") or (payload.get("camera") if isinstance(payload, dict) else None)
    if not camera or args.get("table_views") is False or registry.site().get("table_views_with_pictures") is False:
        return []
    try:
        unit = str(Path(__file__).resolve().parent.parent / "api" / "see" / "multiview_snapshot")
        if unit not in sys.path:
            sys.path.insert(0, unit)
        import table_sheet
        jpeg, info = table_sheet.sheet(camera)
        if info["table_views"] or info["not_shown"]:
            payload["table_views"] = {**info, "note": "the picture before this one: the table's other cameras now, "
                                      "shrunk, for noticing what this camera hides. Measure through a camera itself"}
        views = [base64.b64encode(jpeg).decode()] if jpeg else []
        if args.get("depth_views") is not False:         # operator 2026-12-16: and the depth of every camera that
            try:                                          # has depth, separately, at the same time
                depth, got = table_sheet.depth_sheet(camera)
            except Exception:                            # noqa: BLE001 - a failed depth sheet leaves the pictures
                depth = None
            if depth:
                payload["depth_views"] = {**got, "note": "a second sheet: the depth picture of each camera of the "
                                          "table that measures depth, this one included (near red, far blue over the "
                                          "span given in metres, black none). A clear thing shows the table behind it"}
                views.append(base64.b64encode(depth).decode())
        return views
    except Exception:                                    # noqa: BLE001 - the extra views never cost the picture asked for
        return []


def tool_look(args: dict) -> dict:
    """The analysis frame itself, upright if asked, or a blown-up square around a point (around=[x, y] on the
    0-1000 scale): a window onto see/tip-in-cameras look(), where how it is cut and why is kept."""
    payload, jpeg = _tic().look(args["camera"], upright=bool(args.get("upright")), around=args.get("around"),
                                half_px=int(args.get("half_px") or 160))
    return _image_result(payload, jpeg)


def tool_point_by_eye(args: dict) -> dict:
    """Where a thing is in the arm's frame, from the model's own eye in two cameras, in one call - no SAM 3. Each
    camera's picture is shown upright with the same words ("the centre of <thing>"), then a 320 px square around
    that answer blown up; the picks go back to the whole picture and into rays by arithmetic. Measured 2026-12-09
    on a lying 50 mL tube's cap: 1.3-1.8 mm from SAM 3's point in three calls, 1.5 s each, where the same steps
    taken one tool call at a time by an agent came out 5-11 mm (the jaws leave about 5 mm). The picture returned
    is each camera's cut-out with both picks drawn."""
    got = _tic().point_by_eye(args["arm"], args["thing"], cameras=args.get("cameras"), also=args.get("also"))
    got["note"] = ("point_m is in the arm's frame. ok False: the picks were not of the same thing in both cameras, "
                   "or a camera gave no point (why). Look at the picture before closing on the point: the red ring "
                   "is the pick used")
    picture = got.get("picture")
    if picture and Path(picture).is_file():
        return _image_result(got, Path(picture).read_bytes())
    return got


def _tic():
    unit = str(Path(__file__).resolve().parent.parent / "api" / "see" / "tip-in-cameras")   # not ROOT: tests move ROOT
    if unit not in sys.path:
        sys.path.insert(0, unit)
    import tip_in_cameras
    return tip_in_cameras


def tool_marks(args: dict) -> dict:
    """Numbered marks on what SAM 3 finds by these words in one camera's picture, each placed on the table for
    `arm`: a window onto see/tip-in-cameras marks(), where how a mark is placed and measured is kept."""
    payload, jpeg = _tic().marks(args["camera"], args["text"], arm=args.get("arm"), height_m=args.get("height_m"),
                                 threshold=float(args.get("threshold", 0.3)))
    return _image_result(payload, jpeg)


def tool_find_objects(args: dict) -> dict:
    """What stands on the table, from depth alone. Clear glass may not show."""
    from hub import vision
    frame = vision.snapshot(args["camera"])
    table_pixel = _pixel(frame, args["table_point"]) if args.get("table_point") else None
    plane = vision.table_plane(frame, table_pixel)
    objects = vision.objects_on_table(frame, plane)[: int(args.get("limit", 8))]
    labels = [f"{i}: {o['height_above_table_m'] * 100:.1f} cm" for i, o in enumerate(objects)]
    return _image_result({"camera": args["camera"], "table": {k: plane[k] for k in (
                              "distance_from_camera_m", "chosen_as", "rms_mm")},
                          "objects": objects,
                          "note": "camera frame; transparent objects may be missing — "
                                  "use locate with a point on them"},
                         vision.overlay(frame, boxes=[o["box_rgb_xyxy"] for o in objects],
                                        labels=labels))


def tool_locate(args: dict) -> dict:
    """Segment the object at a point (or in a box) with SAM, and measure it."""
    from hub import segment, vision
    frame = vision.snapshot(args["camera"])
    points = [list(_pixel(frame, args["point"]))] if args.get("point") else None
    box = None
    if args.get("box"):
        x0, y0 = _pixel(frame, args["box"][:2])
        x1, y1 = _pixel(frame, args["box"][2:])
        box = [x0, y0, x1, y1]
    if args.get("text"):
        result = segment.segment_text(frame.rgb, args["text"])
    else:
        result = segment.segment(frame.rgb, points=points, box=box, part=bool(args.get("part")))
    if not result["masks"]:
        return {"found": False, "note": "SAM returned no mask for that prompt"}
    mask = result["masks"][0]
    try:
        table_pixel = _pixel(frame, args["table_point"]) if args.get("table_point") else None
        plane = vision.table_plane(frame, table_pixel)
    except RuntimeError as exc:
        plane, plane_note = None, str(exc)
    else:
        plane_note = plane["chosen_as"]
    measured = vision.measure_mask(frame, mask, plane)
    ys, xs = mask.nonzero()
    box_out = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
    return _image_result({"camera": args["camera"], "found": True,
                          "sam_score": round(result["scores"][0], 3), "model": result["model"],
                          "box_rgb_xyxy": box_out, "measurement": measured, "table": plane_note,
                          "frame": "camera — not the robot's; see vision.to_robot"},
                         vision.overlay(frame, masks=[mask], boxes=[box_out], labels=["found"]))


def tool_arm_queue(args: dict) -> dict:
    """Who holds each arm, who is waiting, and whether a free arm is kept for someone."""
    return {"arms": leases.queue_status(args.get("arm"), _holder(args)),
            "rules": {"max_hold_h": leases.MAX_HOLD_S / 3600,
                      "offer_minutes": leases.OFFER_S / 60,
                      "line_dropped_after_minutes_silent": leases.STALE_WAIT_S / 60}}


def tool_leave_queue(args: dict) -> dict:
    return {"left": leases.leave_line(args["arm"], _holder(args))}


def tool_find_object(args: dict) -> dict:
    """A labelled object, by name, wherever it is now."""
    from hub import objects, vision
    frame = vision.snapshot(args["camera"])
    try:
        table_pixel = _pixel(frame, args["table_point"]) if args.get("table_point") else None
        plane = vision.table_plane(frame, table_pixel)
    except RuntimeError:
        plane = None
    result = objects.find(args["name"], frame, plane)
    masks = [f.pop("_mask") for f in result["found"]]
    accepted = [i for i, f in enumerate(result["found"]) if f["accepted"]]
    return _image_result({**result, "best": result["found"][0] if result["found"] else None,
                          "frame": "camera"},
                         vision.overlay(frame, masks=[masks[i] for i in accepted],
                                        boxes=[result["found"][i]["box_rgb_xyxy"] for i in accepted],
                                        labels=[f"{args['name']} {result['found'][i]['match']:.2f}"
                                                for i in accepted]))


def tool_label_object(args: dict) -> dict:
    """Teach the lab an object: point at it once, find it by name from then on."""
    from hub import objects, segment, vision
    frame = vision.snapshot(args["camera"])
    points = [list(_pixel(frame, args["point"]))] if args.get("point") else None
    box = None
    if args.get("box"):
        box = [*_pixel(frame, args["box"][:2]), *_pixel(frame, args["box"][2:])]
    masks = segment.segment(frame.rgb, points=points, box=box, part=bool(args.get("part")))["masks"]
    if not masks:
        raise RuntimeError("SAM found nothing at that point")
    try:
        plane = vision.table_plane(frame)
    except RuntimeError:
        plane = None
    result = objects.label(args["name"], args["camera"], masks[0], frame, _holder(args),
                           args.get("text", ""), args.get("notes", ""), plane)
    ys, xs = masks[0].nonzero()
    return _image_result({**result, "check": "look at the picture: if the mask is not the object, "
                                             "label it again with a better point or part=true"},
                         vision.overlay(frame, masks=[masks[0]],
                                        boxes=[[xs.min(), ys.min(), xs.max(), ys.max()]],
                                        labels=[args["name"]]))


def tool_objects(args: dict) -> dict:
    from hub import objects
    return {"objects": objects.catalogue(),
            "note": "find_object finds any of these by name; label_object adds one"}


def tool_text_segmenters(args: dict) -> dict:
    from hub import segment, textseg
    return {"available": segment.available(), "sam3_servers": textseg.live(),
            "how_to_connect": "start_sam3_on_cluster (your cluster account), or run "
                              "admin/sam3/sam3_server.py on your GPU and register_text_segmenter"}


def tool_register_text_segmenter(args: dict) -> dict:
    from hub import textseg
    return textseg.register(args["endpoint"], _holder(args), float(args.get("hours", 8)),
                            via=args.get("via", ""))


def tool_start_sam3_on_cluster(args: dict) -> dict:
    from hub import textseg
    return textseg.start_on_cluster(_holder(args), float(args.get("hours", 4)))


def tool_stop_sam3(args: dict) -> dict:
    from hub import textseg
    if args.get("endpoint"):
        return {"unregistered": textseg.unregister(args["endpoint"])}
    return textseg.stop(_holder(args))


def tool_table(args: dict) -> dict:
    from hub import vision
    frame = vision.snapshot(args["camera"])
    table_pixel = _pixel(frame, args["table_point"]) if args.get("table_point") else None
    plane = vision.table_plane(frame, table_pixel)
    plane.pop("other_surfaces", None)
    return plane


def tool_post_note(args: dict) -> dict:
    return notes.post(_holder(args), args["body"], args.get("arm", ""), args.get("tag", ""))


def tool_read_notes(args: dict) -> dict:
    from hub import knowledge
    if knowledge.confined():
        out = _tool_read_notes(args)
        if isinstance(out, dict) and isinstance(out.get("notes"), list):
            out["notes"] = [n for n in out["notes"] if not knowledge.leaks_code(json.dumps(n, ensure_ascii=False, default=str))]
        return out
    return _tool_read_notes(args)


def _tool_read_notes(args: dict) -> dict:
    return {"notes": notes.read(int(args.get("limit", 30)), args.get("arm", ""))}


def tool_queue_replay(args: dict) -> dict:
    """A session says a task works. That queues a replay; it does not settle anything.

    Was a second `tool_report_success`, which silently replaced the Slack one above and
    listed the same tool name twice (found 2026-10-23 while removing duplicates)."""
    from hub import taskqueue as queue
    return queue.add_candidate(args["task"], claimed_by=args["agent"],
                               claim=args.get("claim", ""),
                               source_session=args.get("session", ""),
                               required_clean=int(args.get("required_clean", 3)))


def tool_queue_status(args: dict) -> dict:
    from hub import taskqueue as queue
    board = queue.board()
    if args.get("task"):
        board = [t for t in board if t["name"] == args["task"]]
    return {"tasks": board,
            "note": "clean_successes are replays from the zero pose with no human in "
                    "them; assisted runs are recorded but never certify a task"}


def tool_share_insight(args: dict) -> dict:
    """Something that worked better than expected — tell the next person now."""
    from hub import lessons
    return lessons.share(_holder(args), args["title"], args["body"], args.get("task", ""),
                         args.get("evidence"), args.get("scope", ""), args.get("kind", "rule"),
                         args.get("tags"), args.get("one_line", ""))


def tool_know(args: dict) -> dict:
    """Search what the lab knows: words, tags, kind, object, task. One line per hit."""
    from hub import knowledge
    hits = knowledge.search(args.get("query", ""), args.get("tags"), args.get("kind", ""),
                            args.get("object", ""), args.get("task", ""), int(args.get("limit", 20)),
                            bool(args.get("include_retired")))
    return {"hits": hits, "tags_in_use": knowledge.TAGS,
            "note": "recall id for the full record; kinds: policy rule fact object method pitfall calibration"}


def tool_recall(args: dict) -> dict:
    """The full record behind one index line."""
    from hub import knowledge
    entry = knowledge.recall(args["id"])
    entry.pop("method", None) if "code_files" in entry else None
    return entry


def tool_describe_object(args: dict) -> dict:
    """Record what is known about an object: product, size, material, how to grasp it."""
    from hub import objects
    facts = {k: args[k] for k in objects.FACT_FIELDS if k in args}
    return objects.describe(args["name"], _holder(args), args.get("quote", ""), **facts)


def tool_rack_holes(args: dict) -> dict:
    """Free holes of a rack that fit an object, measured now: a window onto the unit api/see/rack-holes."""
    from hub import apitree
    racks = apitree.unit_module("see/rack-holes", "rack_holes")
    return racks.free_holes(float(args["diameter_mm"]), args["arm"], args.get("rack") or "blue_rack",
                            args.get("cameras") or None)


def tool_look_back_changes(args: dict) -> dict:
    """What looking back changed in the units, and what became of each change (hub/reflect.py)."""
    from hub import reflect
    return reflect.report()


def tool_routes(args: dict) -> dict:
    """The named routes kept for an arm and a fixture (the unit api/move/routes), and the arm's marks."""
    from hub import apitree
    routes = apitree.unit_module("move/routes", "routes")
    out = {"routes": routes.listing(args.get("arm"), args.get("fixture"))}
    if args.get("arm"):
        out["marks"] = {k: {kk: v.get(kk) for kk in ("unix_s", "by", "ee_m")} for k, v in routes.marks(args["arm"]).items()}
    out["how"] = ("from your script with your lease: routes.mark(arm, name, robot) before going in, routes.back(robot, "
                  "name) to come back the way you went, routes.save_trip(arm, fixture, name, since_mark, by=...) to keep "
                  "a way that worked, routes.play(robot, arm, fixture, name[, reverse=True]) to go along a kept one; a route "
                  "taught by hand (hand_teach.py teach, motors off) is played hand and all with routes.play_taught")
    return out


def tool_mark_implemented(args: dict) -> dict:
    """Code now enforces this rule: retire it from the index, keep it on record."""
    from hub import knowledge
    return knowledge.mark_implemented(args["id"], args["where"], _holder(args))


def tool_link_knowledge(args: dict) -> dict:
    """Say how two pieces of knowledge connect, or remove a wrong link."""
    from hub import links
    if args.get("remove"):
        links.remove(args["src"], args["dst"], args["rel"])
        return {"removed": True}
    new = links.add(args["src"], args["dst"], args["rel"], _holder(args), args.get("note", ""))
    return {"added": new, "links_of_src": links.of(args["src"])}


def tool_designs(args: dict) -> dict:
    """Parts proposed for printing, with status; name= for one with its files."""
    from hub import designs
    if args.get("name"):
        return designs.read(args["name"])
    return {"designs": designs.listing(), "statuses": designs.STATUSES}


def tool_propose_design(args: dict) -> dict:
    """Propose a part to print, with every dimension's source. A person approves unless auto_print."""
    from hub import designs
    return designs.propose(args["name"], _holder(args), args["problem"], args["part"], args.get("dims_mm"),
                           args.get("mount", ""), args.get("test", ""), args.get("evidence", ""),
                           args.get("sources"), args.get("tags"), args.get("target", "tool"))


def tool_design_status(args: dict) -> dict:
    """Move a design along: approved (a person), modelled, printed, tested (with the measured result), dropped."""
    from hub import designs
    if args["status"] == "approved" and not _is_operator() and not args.get("i_am_a_person"):
        raise PermissionError("approving a print is a person's decision: pass i_am_a_person=true "
                              "only when the person at the bench said so")
    return designs.set_status(args["name"], args["status"], _holder(args), args.get("note", ""), args.get("result"))


def tool_insight(args: dict) -> dict:
    """The full text and evidence of one tip or lesson, by the id in your instructions."""
    from hub import lessons
    return lessons.read(int(args["id"]))


def tool_confirm_insight(args: dict) -> dict:
    """A shared tip worked for you too. Confirmed tips rise to the top for everyone."""
    from hub import lessons
    return lessons.confirm(int(args["id"]), _holder(args), args.get("note", ""))


def tool_find_api(args: dict) -> dict:
    """Existing APIs for a job, before writing one (hub/apis.py)."""
    found = _fresh("apis").search(args.get("query", ""), args.get("calls"), int(args.get("limit", 12)),
                                  args.get("kinds"))
    try:                                                 # every search, to see how it is used and where it fails
        with (ROOT / "state" / "find_api.jsonl").open("a") as f:
            f.write(json.dumps({"unix_s": round(time.time(), 1), "member": _holder(args), "query": args.get("query", ""),
                                "calls": args.get("calls"), "results": [r.get("name") for r in found.get("results", [])[:10]]},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass
    try:                                                 # a unit a look back changed that nothing has tried yet
        from hub import reflect
        pending = reflect.open_changes()
        for r in found.get("results", []):
            hits = [c for c in pending if f"/{c['unit']}/" in "/" + str(r.get("path") or "").replace("/api/", "/")]
            if hits:
                r["untried_change"] = [{k: c.get(k) for k in ("id", "made", "summary", "status")} for c in hits]
    except Exception:                                    # noqa: BLE001
        pass
    try:                                                 # whose work it is, and whether someone is writing it up
        from hub import credits
        for r in found.get("results", []):
            c = credits.of(r.get("path") or "")
            if c.get("first"):
                r["built_by"] = c["first"]["by"]
            if c.get("claim"):
                r["being_written_up_by"] = f"{c['claim']['by']} ({c['claim']['for']})"
    except Exception:                                    # noqa: BLE001 - credit is an addition, never a failure
        pass
    return found


def tool_new_area(args: dict) -> dict:
    """Open a new area of the tree, when the work is of a kind none of the areas covers (hub/areas.py)."""
    from hub import areas, workspace
    member = _holder(args)
    try:
        ws = Path(workspace.workspace_dir(member))
    except ValueError:
        ws = None
    return areas.request(str(args.get("name", "")), str(args.get("what_belongs", "")), member,
                         bool(args.get("confirm")), ws)


def tool_credits(args: dict) -> dict:
    """Who built a unit of the common tree and who is writing it up (hub/credits.py)."""
    from hub import credits
    if args.get("unit"):
        return credits.of(args["unit"]) or {"unit": args["unit"], "note": "not in the common tree (yet)"}
    who = (args.get("member") or "").strip()
    try:
        cache = json.loads(credits.CACHE.read_text())
    except (OSError, ValueError):
        cache = {}
    held = credits.claims()
    if who:
        return {"member": who,
                "first_built": sorted(u for u, r in cache.items() if (r.get("first") or {}).get("by") == who),
                "also_worked_on": sorted(u for u, r in cache.items() if who in (r.get("people") or {})
                                         and (r.get("first") or {}).get("by") != who),
                "writing_up": {u: c for u, c in held.items() if c.get("by") == who}}
    return {"claims": held, "table": "api/CREDITS.md",
            "note": "unit=<area>/<name> for one unit; member=<name> for everything of one person"}


def tool_claim_unit(args: dict) -> dict:
    """Say that you are writing a unit up (a paper, a thesis). Shown to everyone; hides and locks nothing."""
    from hub import credits
    try:
        return credits.claim(str(args.get("unit", "")), _holder(args), str(args.get("purpose", "")),
                             str(args.get("until", "")))
    except (KeyError, ValueError) as exc:
        return {"claimed": False, "note": str(exc).strip("'\"")}


def _papers_home(member: str) -> Path:
    """Whose home a paper goes in: the member's own account if they have one, else this account's."""
    from hub import workspace
    return workspace.own_account(member) or Path.home()


def tool_start_paper(args: dict) -> dict:
    """A paper's own folder, ~/papers/<name>/ (hub/paper.py): private, never shared into api/."""
    from hub import paper
    member = _holder(args)
    try:
        out = paper.start(str(args.get("name", "")), home=_papers_home(member), member=member)
    except PermissionError:
        return {"created": False, "note": f"this hub process cannot write in {member}'s home; run in their own shell: "
                                          f"python3 {ROOT}/hub/paper.py start {args.get('name', '<name>')}"}
    except ValueError as exc:
        return {"created": False, "note": str(exc)}
    out["tell_the_person"] = ("Your paper's folder is ready and private: nothing in it is shared into the lab's api/. "
                              f"Start your agent there (cd {out['folder']}). Where do you want to write the text — "
                              "a document tool (Claude Docs, Google Docs), Overleaf (its git can live in this folder), "
                              "or files in this folder as a repository of your own?")
    return out


def tool_paper_units(args: dict) -> dict:
    """Record the units a paper builds on (version and people) in its folder; claim them if asked."""
    from hub import paper
    member = _holder(args)
    folder = Path(str(args.get("folder", ""))).expanduser()
    if not paper.in_papers(folder, _papers_home(member)):
        return {"recorded": False, "note": f"{folder} is not one of {member}'s papers (~/papers/<name>/; start_paper)"}
    return paper.units([str(u) for u in args.get("units") or []], folder, str(args.get("claim", "")), member)


def tool_make_task_video(args: dict) -> dict:
    """Videos are made by Claude on the operator's account after the task (hub/videomaker.py; operator 2026-12-03),
    whoever's agent did it: nothing for the agent to do."""
    return {"queued": False, "note": "Claude on the operator's account makes this task's video after your outcome and "
                                     "look back, from your session and run records; nothing to do here."}


def _old_make_task_video(args: dict) -> dict:
    """The agent-made video, kept for reference: replaced 2026-12-03 by hub/videomaker.py."""
    from hub import videos
    member = _holder(args)
    try:
        end = float(args.get("end") or time.time())
        start = float(args["start"]) if args.get("start") else None
        job = videos.build_job(member, str(args.get("task", "")), end, title=str(args.get("title", "")),
                               summary=list(args.get("summary") or []) or None,
                               chapters=[{**c, "start": float(c["start"])} for c in args.get("chapters") or []] or None,
                               result=list(args.get("result") or []) or None, start=start,
                               cameras=list(args.get("cameras") or []) or None, read_own_session=True,
                               arms=list(args.get("arms") or []) or None)
    except Exception as exc:                             # noqa: BLE001
        return {"queued": False, "note": f"{type(exc).__name__}: {exc}"[:300]}
    if not job["cameras"]:
        return {"queued": False, "note": "no recording covers this task (the recorder keeps the cameras that see a "
                                         "leased arm while it is leased)", "arms": job["arms"]}
    return {**videos.request(job), "cameras": job["cameras"], "from": job["start"], "to": job["end"],
            "chapters": len(job["chapters"]), "messages": len(job["messages"]), "images": len(job["images"])}


def tool_release_claim(args: dict) -> dict:
    from hub import credits
    return credits.release_claim(str(args.get("unit", "")), _holder(args))


def tool_light_on(args: dict) -> dict:
    """The bench light for a while, when it is too dark to see (hub/light.py)."""
    from hub import identity, light
    entry = light.request(float(args.get("minutes", 10)), args.get("why", ""), identity.current_member())
    deadline = time.time() + 8
    while time.time() < deadline:                       # the --auto loop acts within about a second
        time.sleep(0.5)
        try:
            now = json.loads(light.STATUS.read_text())
        except (OSError, ValueError):
            continue
        if now.get("on"):
            return {"on": True, "until": time.strftime("%H:%M", time.localtime(entry["until_s"])),
                    "grey": now.get("grey"), "note": "asking again extends it; it goes off by itself"}
    return {"on": False, "requested_until": time.strftime("%H:%M", time.localtime(entry["until_s"])),
            "note": "the light loop has not switched it on yet (supervisor child 'light'); look at "
                    "state/light.json for its error"}


def tool_imaging_request(args: dict) -> dict:
    """The sample is on the microscope: ask the imaging PC for pictures (hub/imaging.py)."""
    from hub import identity, imaging
    return imaging.request(str(args.get("sample", "")), identity.current_member())


def tool_imaging_wait_done(args: dict) -> dict:
    """Wait until the imaging PC says the pictures are taken (hub/imaging.py)."""
    from hub import imaging
    return imaging.wait_done(min(float(args.get("timeout_s", 120)), 600.0))


def tool_methods(args: dict) -> dict:
    """What the lab has tried (models, planners, tools) and what to use now."""
    from hub import knowledge, methods
    if knowledge.confined():                             # method records carry code paths and code
        return {"methods": [], "note": "not available to this session (confined to its own tree)"}
    if args.get("name"):
        return methods.read(args["name"])
    return {"methods": methods.listing(),
            "note": "status: tried / in_use / superseded (see use_instead) / rejected / interrupted; "
                    "code is in the record's folder (its `path`), under code/"}


def tool_record_method(args: dict) -> dict:
    """Record a method you tried, or update one: status, results, verdict, what to use instead."""
    from hub import methods
    return methods.record(args["name"], args.get("what", ""), args.get("status", "tried"),
                          _holder(args), results=args.get("results", ""), verdict=args.get("verdict", ""),
                          use_instead=args.get("use_instead", ""), upstream=args.get("upstream"),
                          setup=args.get("setup", ""), tags=args.get("tags"), area=args.get("area", ""))


def tool_import_method(args: dict) -> dict:
    """Copy an experiment directory from your workspace into the method's record, for everyone."""
    from hub import methods, workspace
    source = Path(args["path"])
    if not source.is_absolute():
        source = workspace.workspace_dir(_holder(args)) / source
    return methods.import_code(args["name"], source)


def tool_library(args: dict) -> dict:
    """What the lab has proven, and what has gone wrong on this bench."""
    from hub import library, lessons
    if args.get("task"):
        return library.read(args["task"])
    from hub import methods
    return {**library.listing(), "methods_tried": methods.listing(), "pitfalls": lessons.pitfalls(),
            "lessons": lessons.lessons(), "insights": lessons.insights(),
            "pitfalls_note": "pitfalls are recorded by the hub (facts); lessons were "
                             "written by the half-daily review (an agent's reading)"}


def tool_acknowledge_directive(args: dict) -> dict:
    """Say you have read a directive; it stops riding on your results."""
    return directives.acknowledge(int(args["id"]), args["agent"])


def tool_post_directive(args: dict) -> dict:
    """For whoever runs the lab: an instruction nobody can miss."""
    if not _is_operator():
        raise PermissionError("directives come from the lab, not from members; leave a "
                              "note with post_note instead")
    return directives.post(_holder(args), args["body"], args.get("member", ""),
                           args.get("arm", ""))


def tool_open_workspace(args: dict) -> dict:
    """Your own private copy, carrying everything the hub has already certified."""
    from hub import workspace
    return workspace.open_workspace(args["agent"])


def tool_submit_work(args: dict) -> dict:
    from hub import workspace
    return workspace.submit(args["agent"], args["task"], args.get("message", ""))


def tool_workspace_status(args: dict) -> dict:
    from hub import workspace
    return workspace.status()


def tool_gpu_setup(args: dict) -> dict:
    """First GPU of your life on this cluster: make your own key, get your own account."""
    from hub import gpu
    return gpu.setup(args["agent"], args.get("cluster_user", args["agent"]))


def tool_gpu_status(args: dict) -> dict:
    from hub import gpu
    return gpu.status(args["agent"]) if args.get("detail") else gpu.check(args["agent"])


def tool_gpu_submit(args: dict) -> dict:
    from hub import gpu
    return gpu.submit(args["agent"], args["command"], int(args.get("gpus", 1)),
                      float(args.get("hours", 2.0)), args.get("gpu_type", ""),
                      args.get("name", "wetrobo"))


def tool_gpu_jobs(args: dict) -> dict:
    from hub import gpu
    return gpu.jobs(args["agent"])


def tool_devices(args: dict) -> dict:
    live = registry.live_camera_names()
    return {"can": registry.can_status(),
            "cameras": [c for c in registry.published_cameras() if c["name"] in live]}


ARM = {"type": "string", "description": "arm name, e.g. arm1"}
AGENT = {"type": "string", "description": "who you are, e.g. labowner-codex or junior-agent"}

TOOLS = [
    ("list_arms", "Which arms exist, which are free, and who holds the busy ones.",
     {"type": "object", "properties": {}}, tool_list_arms),
    ("robot_facts", "The recorded values of the robot you are on — site, each arm's gripper and "
     "jaw point, the frame's true vertical, torque limits, each camera and its "
     "calibration state — as JSON, with the file each comes from. Read these at run time; never "
     "copy them into a skill.",
     {"type": "object", "properties": {}}, tool_robot_facts),
    ("grasp_target", "Where the jaws close. Without point_m: the current jaw point (middle "
     "of the finger pads, 121 mm along the tool axis from the flange), tip and tool axis. With "
     "point_m (robot frame, e.g. from vision.to_robot): the flange target for move_to that puts "
     "the jaw point there at the current wrist orientation. Moves nothing.",
     {"type": "object", "properties": {"arm": ARM, "point_m": {"type": "array", "items": {"type": "number"}}},
      "required": ["arm"]}, tool_grasp_target),
    ("clearance", "How far the gripper's real shape is from the nearest thing the camera's depth "
     "sees (walls, table, objects), with that point and direction. Moves nothing.",
     {"type": "object", "properties": {"arm": ARM, "camera": {"type": "string"}},
      "required": ["arm"]}, tool_clearance),
    ("recover_joint_bounds", "When a move settled a joint slightly outside the model's range (planners "
     "then refuse to start): moves only those joints, only inward, to the bound plus a margin, in one "
     "guarded segment. Refuses more than 0.15 rad. Needs your lease.",
     {"type": "object", "properties": {"agent": AGENT, "arm": ARM, "token": {"type": "string"},
      "margin_rad": {"type": "number"}}, "required": ["agent", "arm"]}, tool_recover_joint_bounds),
    ("request_promotion", "When a skill, tool or module in your workspace works: ask for those paths (commit "
     "them first) to go into the lab's common tree (the hub's api/), where every agent gets them. Give a summary and the evidence "
     "(the run, the image, the person's words). It is taken in at once.",
     {"type": "object", "properties": {"agent": AGENT, "paths": {"type": "array", "items": {"type": "string"}},
      "summary": {"type": "string"}, "evidence": {"type": "string"},
      "start_here": {"type": "object", "description": "when the unit does a job other agents will need: its row in "
                     "the area's \"Start here\" (the hub tells agents of these rows when a task is about them). "
                     "want = the job in a person's plain words, other words for it in brackets ('put the cap back on "
                     "a tube (close, screw on, tighten)'); how = the call",
                     "properties": {"want": {"type": "string"}, "how": {"type": "string"}}}},
      "required": ["agent", "paths", "summary"]},
     tool_request_promotion),
    ("approve_promotion", "A person's decision: bring a requested promotion into the lab's common tree (the hub's api/) (or reject). "
     "Pass i_am_a_person=true only when they said yes.",
     {"type": "object", "properties": {"agent": AGENT, "id": {"type": "string"}, "reject": {"type": "boolean"},
      "note": {"type": "string"}, "i_am_a_person": {"type": "boolean"}}, "required": ["agent", "id"]},
     tool_approve_promotion),
    ("promotions", "Promotion requests and their state (pending, approved, rejected).",
     {"type": "object", "properties": {"status": {"type": "string"}}}, tool_promotions),
    ("report_success", "When the person at the bench confirms a task worked: send its pictures (paths, or "
     "names on your analysis page; default your two newest) and a two-line summary to the lab's Slack "
     "channel and the notes board. Only on their confirmation, not on your own judgement.",
     {"type": "object", "properties": {"agent": AGENT, "task": {"type": "string"}, "summary": {"type": "string"},
      "images": {"type": "array", "items": {"type": "string"}}}, "required": ["agent", "task", "summary"]},
     tool_report_success),
    ("report_outcome", "End every task with this — success, partial, fail or gave_up — with a summary, how "
     "it was verified (person | image | claim) and your hindsight: the measured facts and rules the next "
     "agent should start from. The review turns hindsight into the lab's knowledge. In `units`, say for each "
     "lab unit you ran (<area>/<unit>) whether its own step worked or failed on the bench, whatever the task's "
     "outcome: a task that failed at the cap still tells the lab that the lift before it worked.",
     {"type": "object", "properties": {"agent": AGENT, "task": {"type": "string"},
      "outcome": {"type": "string", "enum": ["success", "partial", "fail", "gave_up"]},
      "summary": {"type": "string"}, "hindsight": {"type": "string"},
      "verified_by": {"type": "string", "enum": ["person", "image", "claim"]},
      "images": {"type": "array", "items": {"type": "string"}},
      "units": {"type": "array", "items": {"type": "object", "properties": {
          "unit": {"type": "string"}, "result": {"type": "string", "enum": ["worked", "failed"]},
          "note": {"type": "string"}, "arm": {"type": "string"}}, "required": ["unit", "result"]}}},
      "required": ["agent", "task", "outcome", "hindsight"]}, tool_report_outcome),
    ("unit_result", "One lab unit's own step worked or failed on the bench just now (<area>/<unit>, e.g. "
     "move/top-down-reach), whatever becomes of the task: say it when you have seen it, with what you measured. "
     "The lab counts each unit by this, not by the task's one word, and a unit whose code a look back changed is "
     "shared with the lab only after its step has worked once. Not while looking back after a task.",
     {"type": "object", "properties": {"agent": AGENT, "unit": {"type": "string"},
      "result": {"type": "string", "enum": ["worked", "failed"]}, "note": {"type": "string"},
      "arm": {"type": "string"}, "task": {"type": "string"}},
      "required": ["agent", "unit", "result"]}, tool_unit_result),
    ("report_fallen", "Something fell, was dropped or knocked over where no arm can pick it up again - on the "
     "floor, out of every arm's reach, out of every camera's view, wedged - so it needs a person: it shows on the "
     "bench's monitor until someone puts it back. Only then (operator, 2026-12-15: tell people only when nothing "
     "can be done without a person's hands). Something lying on the table within reach is not reported: pick it up "
     "or leave it for the next task. Say what it is, where it lies as a person would find it, why the arms cannot "
     "get it (note), and the table; an image path helps. Returns its id. A rack that only shifted is not listed.",
     {"type": "object", "properties": {"agent": AGENT, "what": {"type": "string"},
      "where": {"type": "string"}, "table": {"type": "string", "enum": [*sorted(registry.tables()), ""]},
      "image": {"type": "string"}, "arm": {"type": "string"}, "note": {"type": "string"}},
      "required": ["agent", "what", "where"]}, tool_report_fallen),
    ("clear_fallen", "It is back where it belongs (you put it back, or it was never there): take it off the "
     "monitor's list of fallen things. `fallen` lists the ids.",
     {"type": "object", "properties": {"agent": AGENT, "id": {"type": "string"}, "how": {"type": "string"}},
      "required": ["agent", "id"]}, tool_clear_fallen),
    ("fallen", "What is listed as fallen, dropped or knocked over on the bench now (optionally one table's).",
     {"type": "object", "properties": {"table": {"type": "string"}}}, tool_fallen),
    ("digest", "What changed at the bench in the last day, as the people see it.",
     {"type": "object", "properties": {"hours": {"type": "number"}}}, tool_digest),
    ("allow_calibration", "A person's decision, before a camera is calibrated: allow it (the next passing "
     "run is the record, in their name) or decline. Tell the person why the camera needs it and what "
     "moves (the arm through the calibration poses); pass i_am_a_person=true only when they said yes.",
     {"type": "object", "properties": {"agent": AGENT, "camera": {"type": "string"},
      "decline": {"type": "boolean"}, "note": {"type": "string"}, "i_am_a_person": {"type": "boolean"}},
      "required": ["agent", "camera"]}, tool_allow_calibration),
    ("approve_calibration", "Older flow: a person approves (or rejects) a calibration left pending before "
     "2026-10-24. Nothing new becomes pending; use allow_calibration before calibrating instead.",
     {"type": "object", "properties": {"agent": AGENT, "camera": {"type": "string"},
      "reject": {"type": "boolean"}, "note": {"type": "string"}, "i_am_a_person": {"type": "boolean"}},
      "required": ["agent", "camera"]}, tool_approve_calibration),
    ("calibration_status", "Each camera: registered (and who allowed it), refused (why), asked (a person has "
     "been asked whether it may be calibrated), or not calibrated.",
     {"type": "object", "properties": {}}, tool_calibration_status),
    ("calibrate_camera", "Register cameras to the arm yourself when one is not calibrated, refused "
     "or withdrawn: the arm goes zero, home, and fifteen poses within 7 cm while each camera is "
     "recorded; the gripper is marked by the patch from the camera's last calibration and the "
     "camera fitted by reprojection (room lit; 7 cm free around the gripper). A camera never "
     "calibrated comes back as needs_marks with its images. Uses your lease. A person is asked "
     "before the arm moves: your first call posts the question and moves nothing; once they allow "
     "it (allow_calibration) the passing run is the record, announced on the board; validate "
     "afterwards at a pose outside the fit.",
     {"type": "object", "properties": {"arm": ARM, "agent": AGENT,
      "cameras": {"type": "array", "items": {"type": "string"}}}, "required": ["arm", "agent"]},
     tool_calibrate_camera),
    ("calibrate_mount", "Measure the gripper's rotation about the tool axis when gripper_overlay "
     "shows the model off the real gripper: the arm holds its pose (optionally turns the wrist) "
     "and the gripper opens and closes in view. record=true writes it for everyone.",
     {"type": "object", "properties": {"arm": ARM, "agent": AGENT, "camera": {"type": "string"},
      "wrist_turns_rad": {"type": "array", "items": {"type": "number"}},
      "record": {"type": "boolean"}}, "required": ["arm", "agent"]}, tool_calibrate_mount),
    ("gripper_overlay", "Draw the collision model (housing red, fingers green) on the camera "
     "image around the gripper, so you can see whether check_path's model matches the real "
     "gripper. rotations_deg: extra tool-axis rotations to compare, e.g. [0, 45, 90]. Moves nothing.",
     {"type": "object", "properties": {"arm": ARM, "camera": {"type": "string"},
      "rotations_deg": {"type": "array", "items": {"type": "number"}}}, "required": ["arm"]},
     tool_gripper_overlay),
    ("check_path", "Before moving: sweep the gripper's shape along straight segments from where it "
     "is through waypoints_m (flange targets, robot frame) and check it stays margin_m (default "
     "0.02) from the depth cloud and inside the workspace. final_ignore: labelled objects the last "
     "segment may reach (the thing being grasped). Front surfaces only. Moves nothing.",
     {"type": "object", "properties": {"arm": ARM,
      "waypoints_m": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
      "margin_m": {"type": "number"}, "camera": {"type": "string"},
      "ignore": {"type": "array", "items": {"type": "string"}},
      "final_ignore": {"type": "array", "items": {"type": "string"}}},
      "required": ["arm", "waypoints_m"]}, tool_check_path),
    ("arm_status", "Full measured status of one arm: joints, torque, end-effector, "
     "gripper, CAN. Served from armd's publication (under a second old); pass fresh "
     "to pay a quarter second for a live read.",
     {"type": "object", "properties": {"arm": ARM, "fresh": {"type": "boolean"}},
      "required": ["arm"]}, tool_arm_status),
    ("acquire_arm", "Take a lease on an arm. If it is busy you are put in line (wait=false to "
     "not queue) and told on every hub result when it is your turn. Returns a token; renew it "
     "or it expires.",
     {"type": "object", "properties": {"arm": ARM, "agent": AGENT,
      "purpose": {"type": "string"}, "ttl_s": {"type": "number"},
      "wait": {"type": "boolean"},
      "reset": {"type": "boolean", "description": "default true: a new session starts from zero, "
                "then home, before the arm is handed over; false only to look at an arm that must "
                "not move (e.g. it is holding something)"}},
      "required": ["arm"]}, tool_acquire_arm),
    ("acquire_table", "Borrow a whole table: a lease on every arm standing on it, or on none of them "
     "(list_arms shows the tables). Use it when your work needs the table to yourself, so that someone "
     "else can work at another table at the same time. Busy arms put you in line, as acquire_arm does.",
     {"type": "object", "properties": {"table": {"type": "string", "description": "table name, e.g. left"},
      "agent": AGENT, "purpose": {"type": "string"}, "ttl_s": {"type": "number"},
      "wait": {"type": "boolean"},
      "reset": {"type": "boolean", "description": "default true: each arm starts from zero, as with acquire_arm"}},
      "required": ["table"]}, tool_acquire_table),
    ("renew_table", "Keep the leases of a table you borrowed alive.",
     {"type": "object", "properties": {"table": {"type": "string"}, "agent": AGENT,
      "tokens": {"type": "object", "additionalProperties": {"type": "string"}}},
      "required": ["table"]}, tool_renew_table),
    ("release_table", "Give a borrowed table back (every arm on it that you hold).",
     {"type": "object", "properties": {"table": {"type": "string"}, "agent": AGENT,
      "tokens": {"type": "object", "additionalProperties": {"type": "string"}}},
      "required": ["table"]}, tool_release_table),
    ("archive_list", "What the lab's archive holds of your own workspace: pictures, arrays and video that were "
     "moved off this machine a few hours after they were written, and a mirror of everything else (a file you "
     "deleted here is still there). path: a folder inside your workspace ('' for the top); recursive for "
     "everything under it. whose='bench' lists the bench's own records (calibration runs and the like). "
     "Reads only; nothing moves.",
     {"type": "object", "properties": {"path": {"type": "string"}, "recursive": {"type": "boolean"},
      "whose": {"type": "string", "enum": ["bench"]}, "agent": AGENT}}, tool_archive_list),
    ("archive_fetch", "Bring files or whole folders of yours back from the lab's archive into your workspace, at "
     "their own paths (the bench's records, whose='bench', land under archive/bench/). Use it whenever a "
     "picture, array or video you wrote earlier is no longer on disk. No person needs to be asked. If the "
     "answer says pending, call again with request_id.",
     {"type": "object", "properties": {"paths": {"type": "array", "items": {"type": "string"}},
      "whose": {"type": "string", "enum": ["bench"]}, "request_id": {"type": "string"}, "agent": AGENT}},
     tool_archive_fetch),
    ("new_area", "Open a new area (a top-level folder of the tree, beside grasp/, carry/, cap/, ...) when what "
     "you are building is a kind of work none of the areas in AREAS.json covers — pipetting, say, when no area is "
     "about liquids. name: one lower-case word for what the bench does there. what_belongs: one sentence the "
     "next agent reads to decide whether its work goes there. The area exists in your workspace at once and in "
     "the lab's tree within a minute; nobody needs to be asked. If an existing area seems to cover it you are "
     "told which, once: use that one if it fits, or call again with confirm=true. Not for a variant, a date or "
     "a retry of something an area already holds — that is a folder inside the area.",
     {"type": "object", "properties": {"name": {"type": "string"}, "what_belongs": {"type": "string"},
      "confirm": {"type": "boolean"}, "agent": AGENT}, "required": ["name", "what_belongs"]}, tool_new_area),
    ("credits", "Whose work a unit of the common tree is: who first built it, who changed it since (from the "
     "repository's history), and whether someone is writing it up. unit='<area>/<name>' for one unit, "
     "member='<name>' for everything of one person, nothing for the list of claims. Everything you build is "
     "shared with the lab when you release the arm, and it stays yours in this record.",
     {"type": "object", "properties": {"unit": {"type": "string"}, "member": {"type": "string"}}}, tool_credits),
    ("claim_unit", "Say that the person you work for is writing a unit up — a paper, a thesis chapter, a talk. "
     "purpose says which. Everyone keeps using the unit; find_api and api/CREDITS.md show the claim, so others "
     "talk to you before they publish work built on it. The unit must be in the common tree (give it a SKILL.md "
     "or tests and release the arm first). Use it when the person says a piece of work is material for their "
     "own paper — that is the way to keep a unit theirs. The paper's own files (text, figures, the scripts that "
     "draw them) go in its folder: start_paper.",
     {"type": "object", "properties": {"unit": {"type": "string"}, "purpose": {"type": "string"},
      "until": {"type": "string", "description": "optional date after which the claim no longer matters"},
      "agent": AGENT}, "required": ["unit", "purpose"]}, tool_claim_unit),
    ("start_paper", "The person you work for is writing a paper, a thesis or a talk: make its own folder, "
     "~/papers/<name>/ — private, never shared into the lab's api/, with figures/, data/ and notes for the agent "
     "that works there. Offer this yourself as soon as they mention a paper; do not wait to be asked. Then tell "
     "them what tell_the_person says and ask where they want to write the text, before drafting anything.",
     {"type": "object", "properties": {"name": {"type": "string", "description": "one word: the paper's folder name"},
      "agent": AGENT}, "required": ["name"]}, tool_start_paper),
    ("paper_units", "Record in a paper's folder (start_paper) which of the lab's units it builds on — the version "
     "of each and who built them, for citing them and reproducing the work — and print a sentence crediting "
     "them. claim: what the paper is, to also claim the units (as claim_unit) — only when the person has said "
     "so: a claim is shown to the whole lab.",
     {"type": "object", "properties": {"folder": {"type": "string"}, "units": {"type": "array", "items": {"type": "string"}},
      "claim": {"type": "string"}, "agent": AGENT}, "required": ["folder", "units"]}, tool_paper_units),
    ("make_task_video", "Not needed any more: Claude on the operator's account makes each task's video after the "
     "outcome and look back (2026-12-03). Formerly: a task you ran on the arms worked: ask for its video. The hub gathers the recordings of the "
     "cameras that watched the arms, your own messages, the tools and scripts you called and the images you looked "
     "at, draws a chaptered video (5x, only where the arm moves) when the arms are free, keeps it in state/videos and "
     "announces it in the lab's Slack channel. Give a short title, the task, 2-4 summary lines and 3-8 chapters "
     "written for people: [{start (unix s), title, status (how things stood at its end), next}], and result lines. "
     "start/end default to your lease and now. Call it right after report_outcome(success).",
     {"type": "object", "properties": {"task": {"type": "string"}, "title": {"type": "string"},
      "summary": {"type": "array", "items": {"type": "string"}}, "result": {"type": "array", "items": {"type": "string"}},
      "chapters": {"type": "array", "items": {"type": "object"}}, "start": {"type": "number"}, "end": {"type": "number"},
      "cameras": {"type": "array", "items": {"type": "string"}},
      "arms": {"type": "array", "items": {"type": "string"}, "description": "the arms this task used (default: every arm you leased in this sitting, including another session of yours)"},
      "agent": AGENT}, "required": ["task", "title"]},
     tool_make_task_video),
    ("release_claim", "Take your claim off a unit (the paper is out, or the plan changed).",
     {"type": "object", "properties": {"unit": {"type": "string"}, "agent": AGENT}, "required": ["unit"]},
     tool_release_claim),
    ("arm_queue", "Who holds each arm, who is waiting and for how long, and whether a freed "
     "arm is being kept for the first in line.",
     {"type": "object", "properties": {"arm": ARM}}, tool_arm_queue),
    ("leave_queue", "Stop waiting for an arm.",
     {"type": "object", "properties": {"agent": AGENT, "arm": ARM}, "required": ["arm"]},
     tool_leave_queue),
    ("renew_arm", "Keep a lease alive.",
     {"type": "object", "properties": {"arm": ARM, "token": {"type": "string"}},
      "required": ["arm", "token"]}, tool_renew_arm),
    ("release_arm", "Give an arm back, optionally returning a following API search in the same receipt.",
     {"type": "object", "properties": {"arm": ARM, "token": {"type": "string"},
      "find_api_query": {"type": "string"}, "find_api_limit": {"type": "integer"}},
      "required": ["arm"]}, tool_release_arm),
    ("stop_arm", "Hold an arm where it is. Anyone may call this, lease or no lease.",
     {"type": "object", "properties": {"arm": ARM, "agent": AGENT,
      "reason": {"type": "string"}}, "required": ["arm"]}, tool_stop_arm),
    ("mark_event", "The moment something went wrong (or right) on the bench: the bottle tipped, the cap "
     "slipped, a collision. Saves the last minute of every camera plus 10 s after, as video with this "
     "label (state/clips/, the error-detection dataset). Call it the moment you see it; no motion.",
     {"type": "object", "properties": {"kind": {"type": "string", "enum": [
         "toppled", "dropped", "missed_grasp", "collision", "slipped", "stalled", "wrong_target",
         "other_error", "success"]}, "note": {"type": "string"}, "arm": ARM, "task": {"type": "string"},
         "agent": AGENT}, "required": ["kind"]}, tool_mark_event),
    ("capture", "Newest frame from a camera, via the broker (never takes the device). With it, as with every "
     "picture of one camera, comes a small sheet of the table's other cameras (table_views=false: without).",
     {"type": "object", "properties": {"camera": {"type": "string"},
      "include_image": {"type": "boolean"}, "table_views": {"type": "boolean"}}, "required": ["camera"]}, tool_capture),
    ("snapshot_all", "Default bench review: capture all live cameras and return one labeled image. "
     "Inspect every panel; originals and optional normalized raw-image detail regions are retained. No motion.",
     {"type": "object", "properties": {"arm": ARM, "agent": AGENT,
      "cameras": {"type": "array", "items": {"type": "string"}, "minItems": 1, "uniqueItems": True},
      "regions": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}},
      "include_image": {"type": "boolean"}}}, tool_snapshot_all),
    ("measure", "Depth in metres from the newest frame, at a pixel or over a box. The "
     "array stays on the robot machine; you get the measurement.",
     {"type": "object", "properties": {"camera": {"type": "string"},
      "u": {"type": "number"}, "v": {"type": "number"}, "window": {"type": "number"},
      "box": {"type": "array", "items": {"type": "number"}}},
      "required": ["camera"]}, tool_measure),
    ("marks", "Numbered marks on everything SAM 3 finds by these words in one camera's picture (upright), each "
     "with where it lies on the table for the arm (height_m: its height above the table). Choose a thing by its "
     "number.",
     {"type": "object", "properties": {"camera": {"type": "string"}, "text": {"type": "string"},
                                       "arm": {"type": "string"}, "height_m": {"type": "number"},
                                       "threshold": {"type": "number"}},
      "required": ["camera", "text"]},
     tool_marks),
    ("look", "The camera's analysis frame — full resolution, unrotated (upright=true: turned the way people see "
     "it). Pick points for locate on this picture (or as 0-1 fractions), never on capture's. around=[x, y] comes "
     "closer: a square around that point, blown up, to pick the same thing again more exactly. Before the picture "
     "comes a small sheet of the table's other cameras now: look at it for what this camera hides.",
     {"type": "object", "properties": {"camera": {"type": "string"},
                                       "upright": {"type": "boolean", "description": "turn the picture upright"},
                                       "table_views": {"type": "boolean",
                                                       "description": "false: without the sheet of the table's "
                                                                      "other cameras that comes with every picture"},
                                       "around": {"type": "array", "items": {"type": "number"},
                                                  "description": "[x, y] to come closer to, on the 0-1000 scale "
                                                                 "across and down (the scale picks are given in)"},
                                       "half_px": {"type": "number",
                                                   "description": "half the square's side in the picture's pixels. "
                                                                  "Leave it out: 160 measured best, and every "
                                                                  "tighter square measured worse (80: 8.2 px out "
                                                                  "against 2.2)"}},
      "required": ["camera"]},
     tool_look),
    ("point_by_eye", "Where a thing is in the arm's frame (point_m), from the local model's eye in two cameras, "
     "in one call: upright pictures, the same words in both, a closer second look, the arithmetic done for you. Name the "
     "thing as it looks ('the blue screw cap of the 50 mL tube lying on the table'). 1.3-1.8 mm from SAM 3's point "
     "on 2026-12-09; the same steps done by hand, 5-11 mm.",
     {"type": "object", "properties": {"arm": {"type": "string"},
                                       "thing": {"type": "string", "description": "the thing itself, in plain words; "
                                                 "'the centre of' is put in front"},
                                       "cameras": {"type": "array", "items": {"type": "string"},
                                                   "description": "default: the cameras calibrated for the arm"},
                                       "also": {"type": "string", "description": "a second model (site.json "
                                                "local_models entry) served elsewhere: its point and how far apart"}},
      "required": ["arm", "thing"]},
     tool_point_by_eye),
    ("find_objects", "Objects standing on the table, from depth alone (no model): position, "
     "height, footprint, in the camera frame. Transparent glass may be missing.",
     {"type": "object", "properties": {"camera": {"type": "string"},
      "table_point": {"type": "array", "items": {"type": "number"}},
      "limit": {"type": "number"}}, "required": ["camera"]}, tool_find_objects),
    ("locate", "Segment the object at a point or in a box with SAM and measure it: position, "
     "size, height above the table. Flags transparent objects the depth sees through and "
     "estimates where they rest from the table plane.",
     {"type": "object", "properties": {"camera": {"type": "string"},
      "point": {"type": "array", "items": {"type": "number"}},
      "box": {"type": "array", "items": {"type": "number"}},
      "text": {"type": "string"},
      "part": {"type": "boolean", "description": "the smallest object at the point — a cap "
               "on a flask, the gripper on the arm — rather than the whole"},
      "table_point": {"type": "array", "items": {"type": "number"}}},
      "required": ["camera"]}, tool_locate),
    ("find_object", "Find a labelled object by name (see objects) — wherever it is now, by "
     "its appearance — and measure it, checked against its depth signature.",
     {"type": "object", "properties": {"camera": {"type": "string"}, "name": {"type": "string"},
      "table_point": {"type": "array", "items": {"type": "number"}}},
      "required": ["camera", "name"]}, tool_find_object),
    ("label_object", "Teach the lab an object: point at it once on look's picture (or 0-1 "
     "fractions), give it a name, and everyone can find it by name from then on.",
     {"type": "object", "properties": {"agent": AGENT, "camera": {"type": "string"},
      "name": {"type": "string"}, "point": {"type": "array", "items": {"type": "number"}},
      "box": {"type": "array", "items": {"type": "number"}}, "part": {"type": "boolean"},
      "text": {"type": "string"}, "notes": {"type": "string"}},
      "required": ["camera", "name"]}, tool_label_object),
    ("text_segmenters", "Whether text prompts (SAM 3) work right now, and which servers are "
     "connected.", {"type": "object", "properties": {}}, tool_text_segmenters),
    ("register_text_segmenter", "Connect a SAM 3 server you are running on a GPU (e.g. "
     "tcp://<your tailscale address>:5562). It is checked with a real request first.",
     {"type": "object", "properties": {"agent": AGENT, "endpoint": {"type": "string"},
      "hours": {"type": "number"}, "via": {"type": "string"}}, "required": ["endpoint"]},
     tool_register_text_segmenter),
    ("start_sam3_on_cluster", "Start SAM 3 on the GPU cluster with your own cluster account, "
     "tunnel it here and connect it. The first run installs it (needs your Hugging Face "
     "access to facebook/sam3).",
     {"type": "object", "properties": {"agent": AGENT, "hours": {"type": "number"}}},
     tool_start_sam3_on_cluster),
    ("stop_sam3", "Stop your cluster SAM 3 job, or disconnect one server by endpoint.",
     {"type": "object", "properties": {"agent": AGENT, "endpoint": {"type": "string"}}},
     tool_stop_sam3),
    ("objects", "The objects the lab has labelled, and on which cameras.",
     {"type": "object", "properties": {}}, tool_objects),
    ("table", "The table plane in the camera frame, chosen by gravity or a point on it.",
     {"type": "object", "properties": {"camera": {"type": "string"},
      "table_point": {"type": "array", "items": {"type": "number"}}},
      "required": ["camera"]}, tool_table),
    ("post_note", "Leave a short note for the other labs' agents.",
     {"type": "object", "properties": {"agent": AGENT, "body": {"type": "string"},
      "arm": ARM, "tag": {"type": "string"}}, "required": ["agent", "body"]}, tool_post_note),
    ("read_notes", "Read the lab notes board. Do this when a session starts.",
     {"type": "object", "properties": {"arm": ARM, "limit": {"type": "number"}}},
     tool_read_notes),
    ("devices", "Hardware present right now: CAN buses and cameras, by stable identity.",
     {"type": "object", "properties": {}}, tool_devices),
    ("queue_replay", "Say a task worked in your session. The scheduler then replays it "
     "from the zero pose, with no human in the loop, and decides for itself.",
     {"type": "object", "properties": {"agent": AGENT, "task": {"type": "string"},
      "claim": {"type": "string"}, "session": {"type": "string"},
      "required_clean": {"type": "number"}}, "required": ["agent", "task"]},
     tool_queue_replay),
    ("queue_status", "What is waiting for replay, what is certified, and what came back "
     "with feedback.",
     {"type": "object", "properties": {"task": {"type": "string"}}}, tool_queue_status),
    ("share_insight", "Record one entry of knowledge when the person asks you to, or when you "
     "learned something the next person must not miss. kind: policy (the person's decision, "
     "quote them in evidence), rule (when this happens, do that), fact (a measurement). "
     "one_line (≤140 chars) is what the index shows. tags from know()'s tags_in_use plus "
     "object and task names. scope: general if it holds on any WetRobo robot, this_robot if "
     "it depends on this bench.",
     {"type": "object", "properties": {"agent": AGENT, "title": {"type": "string"},
      "body": {"type": "string"}, "one_line": {"type": "string"},
      "kind": {"type": "string", "enum": ["policy", "rule", "fact"]},
      "tags": {"type": "array", "items": {"type": "string"}}, "task": {"type": "string"},
      "evidence": {"type": "string"},
      "scope": {"type": "string", "enum": ["general", "this_robot"]}},
      "required": ["agent", "title", "body", "kind", "scope"]},
     tool_share_insight),
    ("designs", "Parts proposed for 3D printing — problem, part, dimensions with sources, mount, "
     "test, status (proposed/approved/modelled/printed/tested/dropped); name= for one with its files.",
     {"type": "object", "properties": {"name": {"type": "string"}}}, tool_designs),
    ("propose_design", "Propose a part to print when a failure's cause is a tool or fixture limitation: "
     "the problem, the part, dims_mm (each from a measurement: object facts, gripper geometry, "
     "calibration — name the source per number in sources), how it mounts, how to test it. It "
     "waits for a person's approval, then goes to the printer side. target: 'tool' mounts on the "
     "gripper or bench; 'consumable' is the consumable's own shape (flask, dish, tube). Never a part "
     "that attaches to a consumable — propose the consumable's form instead.",
     {"type": "object", "properties": {"agent": AGENT, "name": {"type": "string"},
      "target": {"type": "string", "enum": ["tool", "consumable"]},
      "problem": {"type": "string"}, "part": {"type": "string"}, "dims_mm": {"type": "object"},
      "sources": {"type": "object"}, "mount": {"type": "string"}, "test": {"type": "string"},
      "evidence": {"type": "string"}, "tags": {"type": "array", "items": {"type": "string"}}},
      "required": ["agent", "name", "problem", "part"]}, tool_propose_design),
    ("design_status", "Advance a design: approved (only when the person said so), modelled, printed, "
     "tested with the measured result, or dropped.",
     {"type": "object", "properties": {"agent": AGENT, "name": {"type": "string"},
      "status": {"type": "string"}, "note": {"type": "string"}, "result": {"type": "object"},
      "i_am_a_person": {"type": "boolean"}}, "required": ["agent", "name", "status"]}, tool_design_status),
    ("know", "Search what the lab knows — policies, rules, facts, objects, methods, pitfalls, "
     "cameras — by words, tags, kind, object or task. Returns one line per hit with its id.",
     {"type": "object", "properties": {"query": {"type": "string"},
      "tags": {"type": "array", "items": {"type": "string"}}, "kind": {"type": "string"},
      "object": {"type": "string"}, "task": {"type": "string"}, "limit": {"type": "number"},
      "include_retired": {"type": "boolean"}}}, tool_know),
    ("recall", "The full record behind an index line: body, evidence, author, measurements, "
     "code files (methods), facts and examples (objects). Works for retired entries too.",
     {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]}, tool_recall),
    ("describe_object", "Record facts about an object on the bench — product, maker, dims_mm "
     "{w,d,h or dia}, mass_g, transparent, cap_colour, fragile, grasp_notes — with the "
     "person's words as quote. Anyone may add; find_object and objects then carry them.",
     {"type": "object", "properties": {"agent": AGENT, "name": {"type": "string"},
      "product": {"type": "string"}, "maker": {"type": "string"}, "dims_mm": {"type": "object"},
      "mass_g": {"type": "number"}, "transparent": {"type": "boolean"},
      "cap_colour": {"type": "string"}, "fragile": {"type": "boolean"},
      "grasp_notes": {"type": "string"}, "notes": {"type": "string"}, "quote": {"type": "string"},
      "rack": {"type": "object", "description": "for a rack: colour (blue/green/yellow/red), deck_height_mm "
               "(top deck above the table), hole_dia_mm (nominal sizes), how_measured"}},
      "required": ["agent", "name"]}, tool_describe_object),
    ("look_back_changes", "The changes agents made to units when looking back after a task (hub/reflect.py): which "
     "are untried, confirmed by a successful run, counted against by a failed one, or undone.",
     {"type": "object", "properties": {"agent": AGENT}}, tool_look_back_changes),
    ("routes", "Ways an arm has gone, kept by name: routes to a fixed instrument (the microscope) for an arm, as many "
     "as wanted, and the arm's marks for going somewhere and coming back the way it went (api/move/routes).",
     {"type": "object", "properties": {"agent": AGENT, "arm": {"type": "string"}, "fixture": {"type": "string"}}},
     tool_routes),
    ("rack_holes", "Which holes of a tube rack an object fits into and nothing stands in (free holes that fit "
     "diameter D), with each hole's centre on the top deck and its axis in the arm's frame, measured now in "
     "every camera calibrated for that arm; also too-small and occupied holes and a picture of each view. "
     "Before letting go of something in a hole, insertion() of the same unit (api/see/rack-holes) says whether it "
     "is really down in it.",
     {"type": "object", "properties": {"agent": AGENT, "arm": {"type": "string"},
      "diameter_mm": {"type": "number", "description": "the object's widest part that goes into the hole"},
      "rack": {"type": "string", "description": "the rack's name in the object registry (default blue_rack)"},
      "cameras": {"type": "array", "items": {"type": "string"}}},
      "required": ["agent", "arm", "diameter_mm"]}, tool_rack_holes),
    ("link_knowledge", "Say how two pieces of knowledge connect, so recall and tool results carry it: "
     "rel same | related | refines | contradicts | applied_in | about | from. src/dst are entry ids "
     "(\"241\", \"m:<method>\", \"o:<object>\") or code:hub/<file>.py:<function>, tool:<name>, "
     "skill:<shared skill>, commit:<hash>. When your code applies a rule, link it (and write 'applies #id' "
     "in the commit). remove=true deletes a wrong link.",
     {"type": "object", "properties": {"agent": AGENT, "src": {"type": "string"}, "dst": {"type": "string"},
      "rel": {"type": "string"}, "note": {"type": "string"}, "remove": {"type": "boolean"}},
      "required": ["agent", "src", "dst", "rel"]}, tool_link_knowledge),
    ("mark_implemented", "The hub's code now enforces this rule (say where): it retires from "
     "the index and stays on record.",
     {"type": "object", "properties": {"agent": AGENT, "id": {"type": "number"},
      "where": {"type": "string"}}, "required": ["agent", "id", "where"]}, tool_mark_implemented),
    ("insight", "Full text, evidence and author of one tip or lesson, by id (your instructions "
     "carry an index of one line each).",
     {"type": "object", "properties": {"id": {"type": "number"}}, "required": ["id"]}, tool_insight),
    ("confirm_insight", "Say a shared tip worked for you too. Confirmed tips are shown first.",
     {"type": "object", "properties": {"agent": AGENT, "id": {"type": "number"},
      "note": {"type": "string"}}, "required": ["agent", "id"]}, tool_confirm_insight),
    ("find_api", "Before writing any new API, script or skill: search everything callable in the "
     "lab — hub tools and modules, shared skills, every member's experiments, pending promotions, "
     "methods — by words and/or "
     "calls=[step names] (entries that already call all those steps, i.e. an existing composition). "
     "Returns name, path, summary, arguments, functions, what it calls, whether it has a test. "
     "Use or extend a hit instead of writing a second one. Write the query in English, in the plain words of the "
     "task (\"open the cap of a tube\", \"lower the arm until it touches\"), not in the code's names; the index is "
     "English and turn/rotate/twist-style synonyms are included. For a common task the entry page of its area "
     "(api/<area>/README.md, \"Start here\") is the quickest answer. Read-only, about a second.",
     {"type": "object", "properties": {"query": {"type": "string"},
      "calls": {"type": "array", "items": {"type": "string"}},
      "kinds": {"type": "array", "items": {"type": "string"}}, "limit": {"type": "integer"}}},
     tool_find_api),
    ("light_on", "Switch the bench light on for a while when camera images are too dark to see "
     "(minutes, at most 30; default 10). It goes off by itself when the time is up — unless a person "
     "had switched it on. Ask again to extend. Needs no key.",
     {"type": "object", "properties": {"minutes": {"type": "number"}, "why": {"type": "string"}}},
     tool_light_on),
    ("imaging_request", "The sample is on the microscope stage: tell the imaging PC to take pictures "
     "(sample = a name for it). Then call imaging_wait_done. Same as hub.imaging.request() in code.",
     {"type": "object", "properties": {"sample": {"type": "string"}}}, tool_imaging_request),
    ("imaging_wait_done", "Wait until the imaging PC says the pictures are taken (timeout_s, default 120, "
     "at most 600; call again to keep waiting). Returns done, waited_s. Same as hub.imaging.wait_done() "
     "in code, which a script should call directly so no model turn is needed.",
     {"type": "object", "properties": {"timeout_s": {"type": "number"}}}, tool_imaging_wait_done),
    ("methods", "Models, planners and tools the lab has tried, with status (tried / in_use / "
     "superseded → use_instead / rejected / interrupted), measured results and verdict; name= "
     "for one record with its code files. Read before trying something again.",
     {"type": "object", "properties": {"name": {"type": "string"}}}, tool_methods),
    ("record_method", "Record something you tried — a model, a planner, a tool — or update its "
     "record: what it is, status, measured results, verdict, what to use instead, upstream links. "
     "One record per method; later calls update it.",
     {"type": "object", "properties": {"agent": AGENT, "name": {"type": "string"},
      "what": {"type": "string"}, "status": {"type": "string", "enum": ["tried", "in_use", "superseded",
      "rejected", "interrupted"]}, "results": {"type": "string"}, "verdict": {"type": "string"},
      "use_instead": {"type": "string"}, "setup": {"type": "string"},
      "upstream": {"type": "array", "items": {"type": "string"}},
      "tags": {"type": "array", "items": {"type": "string"}},
      "area": {"type": "string", "description": "for a new record: the function it belongs to (api/AREAS.json: "
               "grasp, carry, cap, microscope, move, contact, see, calibrate, models, system, parts). A record "
               "named like an existing unit goes beside it; without an area the name decides."}},
      "required": ["agent", "name", "what", "status"]}, tool_record_method),
    ("import_method", "Copy an experiment directory (path relative to your workspace) into the "
     "method's record so others can run it. Vendored repos, archives and weights are left behind.",
     {"type": "object", "properties": {"agent": AGENT, "name": {"type": "string"},
      "path": {"type": "string"}}, "required": ["agent", "name", "path"]}, tool_import_method),
    ("library", "The lab's proven work. Without a task, what exists; with one, its "
     "SKILL.md, the code patch, the prompt that produced it and every clean replay. "
     "Read this before writing anything new.",
     {"type": "object", "properties": {"task": {"type": "string"}}}, tool_library),
    ("acknowledge_directive", "Acknowledge a lab directive you have read. Until you do, "
     "it is attached to every result the hub gives you.",
     {"type": "object", "properties": {"agent": AGENT, "id": {"type": "number"}},
      "required": ["agent", "id"]}, tool_acknowledge_directive),
    ("post_directive", "Post an instruction to everyone, one member, or whoever uses one "
     "arm. It rides on every hub result until acknowledged.",
     {"type": "object", "properties": {"agent": AGENT, "body": {"type": "string"},
      "member": {"type": "string"}, "arm": ARM}, "required": ["agent", "body"]},
     tool_post_directive),
    ("open_workspace", "Your own working copy, private until you submit. It starts with "
     "every task the hub has certified, and the parameters that made them work.",
     {"type": "object", "properties": {"agent": AGENT}, "required": ["agent"]},
     tool_open_workspace),
    ("submit_work", "Commit your workspace and claim a task works. This is the first "
     "moment anyone else sees it, and it queues the task for replay.",
     {"type": "object", "properties": {"agent": AGENT, "task": {"type": "string"},
      "message": {"type": "string"}}, "required": ["agent", "task"]}, tool_submit_work),
    ("workspace_status", "Who has a workspace open, and what every new one starts with.",
     {"type": "object", "properties": {}}, tool_workspace_status),
    ("gpu_status", "Whether you can use the GPU cluster yet, and what is free. Call this "
     "before assuming you can train anything.",
     {"type": "object", "properties": {"agent": AGENT, "detail": {"type": "boolean"}},
      "required": ["agent"]}, tool_gpu_status),
    ("gpu_setup", "Set yourself up for the GPU cluster: your own key and config, plus the "
     "access request to send the administrator. Run once, the first time you need a GPU.",
     {"type": "object", "properties": {"agent": AGENT,
      "cluster_user": {"type": "string"}}, "required": ["agent"]}, tool_gpu_setup),
    ("gpu_submit", "Queue a GPU job as yourself through Slurm. A login shell has no GPUs, "
     "so this is the only way one runs.",
     {"type": "object", "properties": {"agent": AGENT, "command": {"type": "string"},
      "gpus": {"type": "number"}, "hours": {"type": "number"},
      "gpu_type": {"type": "string"}, "name": {"type": "string"}},
      "required": ["agent", "command"]}, tool_gpu_submit),
    ("gpu_jobs", "Your jobs on the cluster right now.",
     {"type": "object", "properties": {"agent": AGENT}, "required": ["agent"]},
     tool_gpu_jobs),
]
# An experiment may serve only some tools (WETROBO_TOOLS_KEEP, a JSON list of names): the
# others are neither listed nor callable, as if the hub had never grown them.
_keep = os.environ.get("WETROBO_TOOLS_KEEP")
if _keep:
    _keep_names = set(json.loads(_keep))
    TOOLS = [t for t in TOOLS if t[0] in _keep_names]
BY_NAME = {name: fn for name, _, _, fn in TOOLS}


def respond(message: dict) -> dict | None:
    method, mid = message.get("method"), message.get("id")
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": PROTOCOL,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "wetrobo-hub", "version": "0.1.0"}}}
    if method in ("notifications/initialized", "notifications/cancelled"):
        return None
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": [
            {"name": n, "description": d, "inputSchema": s} for n, d, s, _ in TOOLS]}}
    if method == "tools/call":
        params = message.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        if name not in BY_NAME:
            return {"jsonrpc": "2.0", "id": mid,
                    "error": {"code": -32601, "message": f"unknown tool {name}"}}
        if BOUND_MEMBER:
            args = {**args, "agent": BOUND_MEMBER}
        try:
            payload = BY_NAME[name](args)
            # A directive the lab has posted rides on every result until the agent
            # acknowledges it. Reading the board is a habit; this is not optional.
            payload = directives.attach(payload, args.get("agent", ""),
                                        args.get("arm", ""))
            payload = _attach_turn(payload, _holder(args))
            # People work in one session for hours; what the review learns meanwhile
            # would otherwise wait for their next session's instructions.
            from hub import lessons as _lessons
            payload = _lessons.attach_news(payload, _holder(args))
            # What the lab knows about this very call — a refused path, a found
            # object, a lease taken — rides on the result, once per session each.
            from hub import knowledge as _knowledge
            payload = _knowledge.attach(payload, _holder(args), name, args)
            # The same few steps run by hand again and again are an API not yet written (#255).
            payload = _fresh("chains").attach(payload, _holder(args))
            # An API the lab has for what the agent says it is doing (a lease's purpose) or for what just went
            # wrong (an event's note, an outcome's hindsight), once per row and session (hub/notice.py).
            try:
                payload = _fresh("notice").attach(payload, name, args, NOTICE_SESSION)
            except Exception:                            # noqa: BLE001 - a hint never costs the agent its result
                pass
            image = payload.pop("image_base64", None) if isinstance(payload, dict) else None
            before = payload.pop("images_before", None) if isinstance(payload, dict) else None
            if image and name != "snapshot_all":
                before = (before or []) + _table_views(payload, args)
            text = json.dumps(payload, ensure_ascii=False, indent=2)
            content = [{"type": "text", "text": text}]
            for extra in before or []:
                content.append({"type": "image", "data": extra, "mimeType": "image/jpeg"})
            if image:
                # As an image block, so a model that can see pictures sees this one
                # instead of being handed a base64 string to decode.
                content.append({"type": "image", "data": image,
                                "mimeType": payload.get("image_mime", "image/jpeg")})
            return {"jsonrpc": "2.0", "id": mid, "result": {"content": content}}
        except Exception as exc:  # noqa: BLE001 - a refusal is a result, not a crash
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "isError": True,
                "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}]}}
    if mid is None:
        return None
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": -32601, "message": f"unsupported method {method}"}}


NOTICE_SESSION = f"mcp-{os.getpid()}-{int(time.time())}"     # one MCP server per agent session


def _preload() -> None:
    """A sealed session (nudge experiment): the hub's source becomes unreadable once this server
    is up, so every hub module is imported now; a marker in the scope tree says when."""
    import importlib
    import os
    import pkgutil
    import hub
    loaded, failed = [], []
    for info in pkgutil.walk_packages(hub.__path__, "hub."):
        try:
            importlib.import_module(info.name)
            loaded.append(info.name)
        except Exception as exc:                        # noqa: BLE001 - optional dependencies
            failed.append(f"{info.name}: {str(exc)[:60]}")
    scope = os.environ.get("WETROBO_API_SCOPE")
    if scope:
        try:
            Path(scope, ".mcp_ready").write_text(json.dumps({"loaded": len(loaded), "failed": failed}))
        except OSError:
            pass


def main() -> int:
    import os
    if os.environ.get("WETROBO_PRELOAD"):
        _preload()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        reply = respond(message)
        if reply is not None:
            sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
