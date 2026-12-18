#!/usr/bin/env python3
"""Measure how well a model on the lab's own machines works the bench: the same tasks, any model, counted.

    python3 benchmark/run.py list                                   # the models (site.json) and the tasks (tasks/)
    python3 benchmark/run.py run --models gemma4-31b --tasks zero_and_lift,gripper_look --repeats 3
    python3 benchmark/run.py report                                 # the table of everything measured so far
    python3 benchmark/run.py report --since 2026-12-07 --markdown

A model is an OpenAI-compatible endpoint with tool calling, named in site/registry/site.json "local_models"
({name: {base_url, model, note}}; "local_model" is the default one). A task is a file in benchmark/tasks/:
what to ask, on which arm, with which hub tools, and the rule the arm's own published state is judged by
(hub/scheduler.judge). Every run goes through hub/localagent.py: the hub's tool server as it is, the model's
scripts in a sandbox, the hub's start pose before and parking after, the verdict from measurements and never from
the model's word. One line per run is appended to state/benchmark/results.jsonl; the run's whole record stays in
state/analysis/localagent/<run>/.

Runs take the arm: one at a time, and only when the arm and its table are free. See README.md for what each task
needs of the bench before it is run.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
TASKS = HERE / "tasks"
RESULTS = ROOT / "state" / "benchmark" / "results.jsonl"


def models() -> dict:
    from hub import registry
    site = registry.site()
    found = dict(site.get("local_models") or {})
    default = site.get("local_model") or {}
    if default.get("model") and default["model"] not in found:
        found[default["model"]] = default
    return {name: conf for name, conf in found.items() if not name.startswith("_")}


def tasks() -> dict:
    out = {}
    for path in sorted(TASKS.glob("*.json")):
        task = json.loads(path.read_text())
        if task.get("task_dir"):                         # a proven task of the lab: its own prompt, arm and rule
            definition = json.loads((ROOT / task["task_dir"] / "task.json").read_text())["definition"]
            task = {**{k: definition[k] for k in ("prompt", "arm", "success") if k in definition}, **task}
        out[path.stem] = task
    return out


def place_of(task: dict) -> dict:
    """Where the task's object stands on this bench today: state/benchmark/places/<place_file> (measured before
    the run; a bench's own, so it is not in the repository). Its values fill {names} in the prompt."""
    if not task.get("place_file"):
        return {}
    path = ROOT / "state" / "benchmark" / "places" / task["place_file"]
    if not path.is_file():
        raise SystemExit(f"this task needs the object's place measured first: {path} ({task.get('needs', '')})")
    return json.loads(path.read_text())


def held_lift(run_dir: str | None, rule: dict, opening_m: float | None = None) -> dict:
    """Was something lifted while it was held? From the watched samples of the run: among those the hub itself
    marked as holding (the hand's last close stopped on something: hub/fallen.py note_grip), how far the highest
    is above the lowest. (hub/scheduler's rose_while_closed counts from the start pose, which is above any
    object on the table.)

    Not the jaw width alone: 2026-12-07 a grip that closed on nothing, opened part way and backed up 3 cm was
    counted as "rose 29.6 mm while holding" by a width band. Nor the hub's mark alone: 2026-12-11 16:02 a close that
    stopped at 8.5 mm on something that was not the 10.5 mm microtube rose 29.6 mm and was counted held (the run's
    own check said DROPPED; the operator saw an empty hand in the posted video). A rule with "width_mm": [lo, hi]
    counts only samples whose jaws are inside the object's width (`opening_m`: the gripper's full opening)."""
    try:
        samples = json.loads((Path(run_dir) / "watched.json").read_text())
    except (OSError, ValueError, TypeError):
        return {"ok": False, "why": "no watched samples"}
    if not any("holding" in s for s in samples):
        return {"ok": None, "why": "not judged: this run's samples do not say whether the hand held something"}
    band = rule.get("width_mm")
    def in_band(s):
        if not band or not opening_m or s.get("gripper") is None:
            return True
        return band[0] <= float(s["gripper"]) * opening_m * 1000 <= band[1]
    held = [s["ee"] for s in samples if s.get("ee") and s.get("holding") and in_band(s)]
    if len(held) < 2:
        # Say what the jaws DID stop on. "no close stopped within the object's 9-12 mm" reads as "it never
        # gripped anything", and on 2026-12-15 that cost an hour of the wrong explanation: all five
        # microtube runs had closed, every one of them at 8.1-8.5 mm, just under the band's floor. The band
        # still decides; the line now says what it refused.
        widths = sorted({round(float(s["gripper"]) * opening_m * 1000, 1) for s in samples
                         if s.get("holding") and s.get("gripper") is not None}) if opening_m else []
        why = (f"no close stopped within the object's {band[0]}-{band[1]} mm" if band and opening_m
               else "no close of the gripper stopped on something")
        if widths:
            why += "; the jaws did stop at " + ", ".join(f"{w:g}" for w in widths[:4]) + " mm"
        return {"ok": False, "why": why, "held_samples": len(held), "closed_mm": widths[:8]}
    up = rule.get("up") or [0.0, 0.7071, 0.7071]
    heights = [sum(a * b for a, b in zip(ee, up)) for ee in held]
    rose = (max(heights) - min(heights)) * 1000
    return {"ok": rose >= rule["at_least_mm"], "why": f"rose {rose:.1f} mm while holding, needed {rule['at_least_mm']}",
            "held_samples": len(held)}


def printed_verdict(run_dir: str | None, rule: dict) -> dict:
    """What the run's own check printed last about the outcome, read by the bench from the run's script outputs: a
    task step that measures and prints a line "VERDICT: ..." (the rule's "about": words that line has; its "fail": the
    words that mean the outcome is fail). Only a fail is taken. A check that found something can still be wrong, and
    a run that never printed one is left as the other measures judged it.

    2026-12-12 01:23: the run's check found no tube in the new hole, and the run's report said the tube stood there.
    The hold and the lift were real, so the bench counted a success until the run was corrected by hand."""
    if not run_dir:
        return {"ok": None, "why": "no record of the run"}

    def number(path: Path) -> int:
        return int("".join(ch for ch in path.name if ch.isdigit()) or 0)

    last = None
    for out in sorted(Path(run_dir).glob("script_*.out.txt"), key=number):
        try:
            lines = out.read_text(errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            if line.startswith("VERDICT:") and rule["about"] in line:
                last = (out.name, line[len("VERDICT:"):].strip())
    if last is None:
        return {"ok": None, "why": f"its own check printed no verdict about the {rule['about']}"}
    return {"ok": rule["fail"] not in last[1], "why": f"its own check printed \"{last[1]}\" ({last[0]})"[:300]}


def taken(judged: dict, said: dict, needed: bool) -> dict:
    """What the bench makes of the run's own printed check beside its own measures.

    A printed fail is the outcome. With `needed`, a run that printed no verdict is left unjudged rather than
    passed by the other measures: on this task those measures are a hold and a 20 mm rise, and on 2026-12-12
    reading back all 22 runs showed 8 rows passed on a lift alone, where the tube had gone on the table or
    stayed in the jaws. A check that printed a pass can still be wrong, so it only leaves the rest as it was."""
    ok = judged.get("ok")
    if said.get("ok") is False:
        ok = False
    elif said.get("ok") is None and needed:
        ok = None
    return {"ok": ok, "why": "; ".join(x for x in (said.get("why"), judged.get("why")) if x)}


def _opening_m(arm: str | None) -> float | None:
    """The arm's gripper's full opening (site/arms/<arm>.json), for judging a hold by the object's width."""
    try:
        return float(json.loads((ROOT / "site" / "arms" / f"{arm}.json").read_text())["gripper"]["max_opening_m"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def placed_at(arm: str, rule: dict) -> dict:
    """Does the thing lie where it was to be put? Measured by the bench after the run, with the arm folded: the
    thing found by words in one camera (marks: SAM 3, the table's plane at height_m) nearest the target point
    (forward, left in the arm's table frame), within within_m. The model's own report is not taken for it.

    A thing SAM 3 cannot see (a clear tube) is measured by eye instead when the rule gives "ends" (two words, one per
    end) and "cameras": tip_in_cameras.ends_by_eye on fresh pictures, its middle against the target. The eye is the
    run's model's (the one the RTX serves): its two ends are measured, not taken from the run's report."""
    tf, tl = rule["target_table"]
    if rule.get("ends"):
        return _placed_by_eye(arm, rule, tf, tl)
    from hub import mcp_server
    best = None
    for text in rule["texts"]:
        try:
            marks = mcp_server.tool_marks({"camera": rule["camera"], "text": text, "arm": arm,
                                           "height_m": rule.get("height_m", 0.014)})["marks"]
        except Exception as exc:                        # noqa: BLE001 - not judged rather than a broken row
            return {"ok": None, "why": f"not judged: marks failed ({type(exc).__name__}: {exc})"[:200]}
        for m in marks:
            if m.get("table_m") and m.get("elongation", 0) >= rule.get("min_elongation", 0):
                d = ((m["table_m"][0] - tf) ** 2 + (m["table_m"][1] - tl) ** 2) ** 0.5
                if best is None or d < best[0]:
                    best = (d, text, m["table_m"])
        if best and best[0] <= rule["within_m"]:
            break
    if best is None:
        return {"ok": None, "why": f"not judged: {rule['camera']} found nothing by {rule['texts']}"}
    return {"ok": best[0] <= rule["within_m"], "found_table_m": best[2],
            "why": f"lies {best[0] * 100:.1f} cm from the target (\"{best[1]}\" in {rule['camera']}), needed "
                   f"{rule['within_m'] * 100:.0f}"}


LOOKS = 3                                               # one look decides nothing: this measure is their median
AGREE_M = 0.02                                          # two looks this near the median decide; scattered ones do not


def _placed_by_eye(arm: str, rule: dict, tf: float, tl: float) -> dict:
    """Where the thing lies, from LOOKS looks of its own, not one, and by its own eye: the rule's "model" is a
    site.json local_models entry, so the yardstick stays one model while the model under test changes.

    From LOOKS looks, not one: on 2026-12-12 single looks at the same
    unmoved microtube read 233, 713, 948 and 1360 mm from its hole while three looks at the same tube agreed
    within 5 mm. Fewer than two looks that place both ends is not judged, and so is a set of looks in which
    fewer than two lie within AGREE_M of their median: at 23:27 that night three looks fell 137 mm apart and
    the row was written as a failure, which looks that far apart cannot tell from a hit."""
    import statistics
    unit = str(Path(__file__).resolve().parent.parent / "api" / "see" / "tip-in-cameras")
    if unit not in sys.path:
        sys.path.insert(0, unit)
    looks, missed, pictures = [], None, []
    for _ in range(int(rule.get("looks", LOOKS))):
        try:
            import tip_in_cameras
            got = tip_in_cameras.ends_by_eye(arm, rule["ends"], cameras=rule.get("cameras"),
                                             height_m=rule.get("height_m", 0.014), model=rule.get("model"))
        except Exception as exc:                        # noqa: BLE001 - not judged rather than a broken row
            return {"ok": None, "why": f"not judged: ends_by_eye failed ({type(exc).__name__}: {exc})"[:200]}
        pictures += list(got.get("pictures") or [])
        if got.get("ok") and got.get("table_m"):
            looks.append(got)
        else:
            missed = got.get("why") or got.get("table_frame")
    if len(looks) < 2:
        return {"ok": None, "pictures": pictures,
                "why": f"not judged: the eye placed both ends in {len(looks)} of {rule.get('looks', LOOKS)} looks "
                       f"({missed})"[:200]}
    middle = [statistics.median(g["table_m"][i] for g in looks) for i in (0, 1)]
    offs = [((g["table_m"][0] - middle[0]) ** 2 + (g["table_m"][1] - middle[1]) ** 2) ** 0.5 for g in looks]
    apart = max(offs)
    agreed = [g for g, off in zip(looks, offs) if off <= AGREE_M]
    if len(agreed) < 2:
        return {"ok": None, "looks": len(looks), "apart_mm": round(apart * 1000, 1), "pictures": pictures,
                "why": f"not judged: the {len(looks)} looks that placed both ends fell {apart * 1000:.0f} mm "
                       f"apart, too far to tell {rule['within_m'] * 100:.0f} cm from a miss"}
    middle = [statistics.median(g["table_m"][i] for g in agreed) for i in (0, 1)]
    d = ((middle[0] - tf) ** 2 + (middle[1] - tl) ** 2) ** 0.5
    return {"ok": d <= rule["within_m"], "found_table_m": [round(v, 4) for v in middle],
            "length_m": statistics.median(g["length_m"] for g in agreed if g.get("length_m")) if
            any(g.get("length_m") for g in agreed) else None,
            "looks": len(looks), "agreed": len(agreed), "apart_mm": round(apart * 1000, 1), "pictures": pictures,
            "why": f"lies {d * 100:.1f} cm from the target (the middle of {len(agreed)} of {len(looks)} looks at "
                   f"its two ends by eye, {looks[0].get('model')}, which fell {apart * 1000:.0f} mm apart), needed "
                   f"{rule['within_m'] * 100:.0f}"}


STUCK_RUNS = 3                                          # runs in a row that found it unmoved before the bench says so
STUCK_M = 0.015                                         # how near its start those finds must all lie


def second_eye(row: dict) -> dict:
    """The second eye's measure of a run, when the yardstick's own eye could not see the thing at all.

    2026-12-13 23:24: the yardstick (gemma4-31b) placed the clear tube's two ends in 1 look of 3 and the night's
    rows would all have read "not judged", while qwen38-27b-rtx6000 placed them 3 of 3 within 2.6 mm on the same
    pictures. The second eye never decides a verdict - judged_ok stays the yardstick's - it only says where the
    thing lay, named, so a night the yardstick was blind for is still on the record."""
    return ((row.get("placed") or {}).get("second") or {})


def bench_found(row: dict):
    """What the bench's own measure says about a run: (did it reach the target, where it lies).

    The yardstick's, or the second eye's where the yardstick saw nothing. judged_ok also carries the run's other
    checks, so it is the answer wherever the yardstick measured at all."""
    placed = row.get("placed") or {}
    if placed.get("found_table_m") is not None:
        return row.get("judged_ok"), placed["found_table_m"]
    second = second_eye(row)
    return second.get("ok"), second.get("found_table_m")


def scene_stuck(found: list[dict], task: str, place: str | None, start_table_xy) -> str:
    """Say when a row of runs has been measuring the scene and not the model.

    The eight runs of move_lying_tube_to_target_eye on 2026-12-13 (00:38-02:20) and both models' 0 of 10 that
    morning were one thing: the wrist camera's own cable hung across the 50 mL tube, so every approach stopped
    33-35 mm above the table and the tube never left its start spot. Gemma had scored 6 of 10 on the same task
    the day before. Each row said only how far the tube lay from the target; nothing said that the bench had
    been measuring an unchanged scene since the first run, and a night went into finding that out by hand.

    This only reports. It stops no run and refuses nothing: the operator's word is that the experiment keeps
    going with the cable in the way, and whether to run more is theirs to decide.
    """
    mine = [r for r in found if r.get("task") == task and r.get("place") == place][-STUCK_RUNS:]
    if len(mine) < STUCK_RUNS:
        return ""
    at = []
    for r in mine:
        got_there, put = bench_found(r)
        if got_there is not False or not put:            # a pass, or a run the bench could not measure, says nothing
            return ""
        at.append(put)
    middle = [statistics.median(p[i] for p in at) for i in (0, 1)]
    apart = max(((p[0] - middle[0]) ** 2 + (p[1] - middle[1]) ** 2) ** 0.5 for p in at)
    if apart > STUCK_M:                                  # it did move between runs: the runs differ, so measure them
        return ""
    where = "in the same spot"
    if start_table_xy:
        d = ((middle[0] - start_table_xy[0]) ** 2 + (middle[1] - start_table_xy[1]) ** 2) ** 0.5
        where = (f"within {d * 1000:.0f} mm of where it starts" if d <= 0.05 else
                 f"in the same spot, {d * 100:.0f} cm from where it starts")
    names = sorted({r["model"] for r in mine if r.get("model")})
    return (f"THE SCENE, NOT THE MODEL: the last {len(mine)} runs of {task} ({', '.join(names)}, since "
            f"{mine[0].get('when')}) all ended with it {where} - the {len(mine)} finds {apart * 1000:.0f} mm "
            f"apart. Nothing on this bench has moved. Look at a wrist picture for a cable or anything lying "
            f"over it before running more.")


def one(model_name: str, conf: dict, task_name: str, task: dict, repeat: int) -> dict:
    from hub import localagent
    place = place_of(task)                              # a place may name the arm too: the same task on another table
    task = {**task, "prompt": task["prompt"].format(**place) if place else task["prompt"],
            "arm": place.get("arm") or task.get("arm")}
    from hub import leases                              # a member's bench run: a program and a table the lab has
    leases.only_shared_work(task.get("arm") or "", writes=[RESULTS])
    os.environ["WETROBO_LOCAL_MODEL_ENTRY"] = json.dumps(conf)
    started = time.time()
    try:
        r = localagent.run(task["prompt"], task.get("arm"), task.get("tools"), task.get("success"),
                           max_steps=int(task.get("max_steps", localagent.MAX_STEPS)),
                           label=f"bench-{task_name}-{model_name}", writable=task.get("writable"),
                           script_timeout_s=float(task.get("script_timeout_s", localagent.SCRIPT_TIMEOUT_S)),
                           **({"max_seconds": float(conf.get("max_wall_s") or task["max_wall_s"])} if task.get("max_wall_s") else {}))
    except BaseException as exc:                         # noqa: BLE001 - a run that broke is a row too
        r = {"errors": [f"{type(exc).__name__}: {exc}"[:300]]}
        if isinstance(exc, KeyboardInterrupt):
            raise
    judged = r.get("judged") or {}
    if task.get("held_lift") and r.get("run"):          # this task's own measure, with the hub's rule
        own = held_lift(r["run"], task["held_lift"], opening_m=_opening_m(task.get("arm")))
        judged = {"ok": None if own["ok"] is None else bool(judged.get("ok", True)) and own["ok"],
                  "why": "; ".join(x for x in (own["why"], judged.get("why")) if x)}
    placed = {}
    if task.get("placed_at") and r.get("run"):          # where the thing lies afterwards, measured by the bench
        rule = {**task["placed_at"], **(place.get("placed_at") or {})}
        put = placed_at(task["arm"], rule)
        judged = {"ok": None if put["ok"] is None or judged.get("ok") is None else bool(judged.get("ok", True)) and put["ok"],
                  "why": "; ".join(x for x in (put["why"], judged.get("why")) if x)}
        placed = {k: put[k] for k in ("ok", "found_table_m", "length_m", "looks", "agreed", "apart_mm")
                  if put.get(k) is not None}
        if put.get("ok") is None and rule.get("ends") and rule.get("model_second"):   # the yardstick saw nothing
            try:
                other = placed_at(task["arm"], {**rule, "model": rule["model_second"]})
            except Exception as exc:                    # noqa: BLE001 - a second look never costs a run its row
                other = {"why": f"the second eye failed ({type(exc).__name__}: {exc})"[:200]}
            placed["second"] = {"model": rule["model_second"],
                                **{k: other[k] for k in ("ok", "found_table_m", "length_m", "looks", "agreed",
                                                         "apart_mm", "why") if other.get(k) is not None}}
            print(f"the yardstick saw nothing; {rule['model_second']} says: {placed['second'].get('why')}", flush=True)
    if task.get("printed_verdict") and r.get("run"):    # what the run's own check printed about the outcome
        said = printed_verdict(r["run"], task["printed_verdict"])
        judged = taken(judged, said, bool(task["printed_verdict"].get("needed")))
    row = {"when": time.strftime("%Y-%m-%d %H:%M", time.localtime(started)), "unix_s": round(started),
           "model": model_name, "served_as": conf["model"], "task": task_name, "place": task.get("place_file"), "repeat": repeat,
           "judged_ok": judged.get("ok"), "judged_why": judged.get("why"),
           "finished": (r.get("finished") or {}).get("outcome"), "report": (r.get("finished") or {}).get("report"),
           "steps": r.get("steps"), "tool_calls": r.get("tool_calls"), "scripts": r.get("scripts"),
           "model_s": r.get("model_s"), "wall_s": r.get("wall_s"), "tokens_in": r.get("tokens_in"),
           "tokens_out": r.get("tokens_out"), "errors": r.get("errors") or [], "measured": r.get("measured"),
           "run": r.get("run"), "hub_commit": _commit(), "by": _who()}
    if placed:
        row["placed"] = placed
        try:
            note = scene_stuck(rows() + [row], task_name, task.get("place_file"), place.get("start_table_xy"))
        except Exception as exc:                        # noqa: BLE001 - a look back never costs a run its row
            note = ""
            print(f"(could not look back over the earlier runs: {type(exc).__name__}: {exc})", flush=True)
        if note:
            row["scene_stuck"] = note
            print(note, flush=True)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    if r.get("run"):
        row["video"] = film(r["run"])
    return row


VIDEO_LOG = ROOT / "state" / "benchmark" / "videos.log"


def film(run_dir) -> dict:
    """Every run gets its task video, drawn and posted by benchmark/video.py at low priority in its own process, so
    the next run starts at once. A local run reports no outcome to the hub, so the video watcher never films it;
    until 2026-12-10 the script was started by hand and most runs went without a video (operator, 2026-12-10:
    「なぜ動画が来てない」)."""
    if os.environ.get("WETROBO_BENCH_NO_VIDEO"):
        return {"started": False, "why": "WETROBO_BENCH_NO_VIDEO is set"}
    VIDEO_LOG.parent.mkdir(parents=True, exist_ok=True)
    log = open(VIDEO_LOG, "a")
    # A run judged a success (or partly) is drawn and kept for Claude to check its pictures before posting: 2026-12-11
    # a lift of nothing went out to #video-success as a partial success (operator: 「なにもつかんでないよ！こわ！！」).
    proc = subprocess.Popen([sys.executable, str(ROOT / "benchmark" / "video.py"), str(run_dir), "--hold-unless-fail"],
                            cwd=str(ROOT),
                            stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    return {"started": True, "pid": proc.pid, "log": str(VIDEO_LOG)}


def _commit() -> str:
    # safe.directory: run from a member's own account, git refuses a repository another user owns, and the
    # row's hub_commit came out empty - member_d's run of 12-11 says "" (2026-12-15).
    r = subprocess.run(["git", "-c", f"safe.directory={ROOT}", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                       capture_output=True, text=True)
    return r.stdout.strip()


def _who() -> str:
    """Who ran this: the member acting (WETROBO_MEMBER, the account if it is not the operator's, the workspace),
    else the operator's member name. 2026-12-15: a row said only `qwen4-35b-laptop`, and who had run it could be
    found only by matching its time against the lease log."""
    from hub import identity
    return identity.current_member() or identity.operator_member()


def rows(since: str = "") -> list[dict]:
    try:
        lines = RESULTS.read_text().splitlines()
    except OSError:
        return []
    out, corrections = [], {}
    for line in lines:
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("corrects"):                          # a later row that corrects a verdict; the first stays as written
            corrections[rec["corrects"]] = rec
        else:
            out.append(rec)
    for r in out:
        fix = corrections.get(r.get("run"))
        if fix:
            r.update({"judged_ok": fix.get("judged_ok"), "judged_why": fix.get("judged_why"), "corrected": fix.get("why")})
    return [r for r in out if not since or r["when"] >= since]


def correct(run: str, judged_ok: bool | None, judged_why: str, why: str) -> dict:
    """Append a correction of one run's verdict (the run's own row is not rewritten)."""
    rec = {"corrects": run, "judged_ok": judged_ok, "judged_why": judged_why, "why": why,
           "when": time.strftime("%Y-%m-%d %H:%M")}
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def table(found: list[dict]) -> list[dict]:
    """One line per model and task: how many runs, how many the measurements judged done, how many the model
    ended itself, and the medians of turns and time."""
    groups: dict[tuple, list] = {}
    for r in found:
        groups.setdefault((r["model"], r["task"]), []).append(r)
    out = []
    for (model, task), g in sorted(groups.items()):
        judged = [r for r in g if r.get("judged_ok") is not None]
        med = lambda key: (round(statistics.median(v), 1) if (v := [r[key] for r in g if r.get(key) is not None]) else None)  # noqa: E731
        out.append({"model": model, "task": task, "runs": len(g),
                    "judged_ok": f"{sum(bool(r['judged_ok']) for r in judged)}/{len(judged)}" if judged else "-",
                    "finished": f"{sum(r.get('finished') is not None for r in g)}/{len(g)}",
                    "steps": med("steps"), "model_s": med("model_s"), "wall_s": med("wall_s"),
                    "errors": sum(bool(r.get("errors")) for r in g)})
    return out


def show(lines: list[dict], markdown: bool = False) -> str:
    cols = ["model", "task", "runs", "judged_ok", "finished", "steps", "model_s", "wall_s", "errors"]
    head = {"judged_ok": "judged ok", "model_s": "model s", "wall_s": "wall s"}
    data = [[head.get(c, c) for c in cols]] + [[str(r.get(c) if r.get(c) is not None else "-") for c in cols] for r in lines]
    if markdown:
        return "\n".join("| " + " | ".join(row) + " |" + ("\n|" + "---|" * len(cols) if i == 0 else "") for i, row in enumerate(data))
    widths = [max(len(row[i]) for row in data) for i in range(len(cols))]
    return "\n".join("  ".join(cell.ljust(w) for cell, w in zip(row, widths)) for row in data)


def _stop(signum, frame):
    """A TERM ends the run in hand as Ctrl-C does: the harness gives the leases back and folds the arm. (Killed
    outright on 2026-12-08, twice, a run left its arm leased at the working pose.)"""
    raise KeyboardInterrupt


def main(argv=None) -> int:
    import signal
    signal.signal(signal.SIGTERM, _stop)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("--models", required=True, help="comma-separated names from site.json local_models")
    r.add_argument("--tasks", required=True, help="comma-separated task names (benchmark/tasks/<name>.json)")
    r.add_argument("--repeats", type=int, default=1)
    r.add_argument("--place", help="a place file (state/benchmark/places/) to use instead of each task's own: the "
                                   "same task on the other table, e.g. hold_lying_tube_body_eye.right.json")
    rep = sub.add_parser("report")
    rep.add_argument("--since", default="", help="YYYY-MM-DD")
    rep.add_argument("--markdown", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "list":
        print("models:")
        for name, conf in models().items():
            print(f"  {name:16} {conf.get('base_url')}  ({conf.get('note', '')[:80]})")
        print("tasks:")
        for name, task in tasks().items():
            print(f"  {name:16} arm={task.get('arm') or '-':5} {task.get('what', '')[:90]}")
        return 0
    if a.cmd == "report":
        print(show(table(rows(a.since)), a.markdown))
        return 0
    have_models, have_tasks = models(), tasks()
    for name in a.models.split(","):
        if name not in have_models:
            raise SystemExit(f"no model {name!r} in site.json local_models; there: {', '.join(have_models)}")
    for name in a.tasks.split(","):
        if name not in have_tasks:
            raise SystemExit(f"no task {name!r}; there: {', '.join(have_tasks)}")
    for model_name in a.models.split(","):
        for task_name in a.tasks.split(","):
            for k in range(1, a.repeats + 1):
                task = have_tasks[task_name] if not a.place else {**have_tasks[task_name], "place_file": a.place}
                row = one(model_name, have_models[model_name], task_name, task, k)
                print(json.dumps({key: row[key] for key in ("when", "model", "task", "repeat", "judged_ok", "judged_why",
                                                              "finished", "steps", "model_s", "wall_s", "errors")},
                                 ensure_ascii=False), flush=True)
    print(show(table(rows(time.strftime("%Y-%m-%d")))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
