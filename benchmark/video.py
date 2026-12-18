"""A task video of one local-model run, made as the hub's other task videos are.

    python3 benchmark/video.py state/analysis/localagent/<run>            # draw it, post it to its outcome's channel
    python3 benchmark/video.py state/analysis/localagent/<run> --hold     # draw it and keep it for a look
    python3 hub/videos.py --post <id>                                     # post one that was kept

A run of hub/localagent.py reports no outcome to the hub, so the video watcher never sees it: until 2026-12-08 no
local model's run had a video, and a Codex run's video was taken for one. This builds the job from the run's own
record (transcript.jsonl: what the model said and called, with times; the harness's verdict) and the day's camera
recordings, names the agent with its model and how it was run (thinking depth, proposals and reviewers), and
draws it at low priority: both tables' runs go on meanwhile (operator, 2026-12-08: the model's name in the video
and in the post; both tables always running).

The title comes from the task file ("video": {"title", "title_ja"}), the chapters from what the scripts did.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# The run's own report goes into the video WHOLE. 2026-12-13 the operator asked for the Result not to be
# abbreviated and the slides were changed to page it; the 2000-character slice upstream stayed, so a long
# report still arrived cut off mid-sentence - "Carry and lower: first try (offset 0,0) " and nothing more -
# and on 2026-12-15 the operator said it was abbreviated as ever. There is no cap now: taskvideo's
# result_slides breaks the words over as many slides as they need.

# what a script did, by the words in it, in the order a task goes
STAGES = [("Finding it", ("point_of(", "marks(", "point_on_table(")),
          ("Reaching over it", ('"approach"', "'approach'", "_to(arm")),
          ("Closing on it", ('"close"', "'close'", "grip_camera_height", "close_reviewed")),
          ("Lifting and holding", ("up * 0.03", "up*0.03")),
          ("Letting go", ('"release"', "'release'", "release(arm")),
          ("Folding away", ("park(", '"home"', "'home'"))]


def stage_of(name: str, code: str) -> str | None:
    """The chapter a call opens: one stage, or the first and the last of the stages one script went through."""
    if name in ("marks",):
        return "Finding it"
    if name != "run_python":
        return None
    did = [title for title, words in STAGES if any(w in code for w in words)]
    if not did:
        return None
    return did[0] if len(did) == 1 else f"{did[0]}, then {did[-1][0].lower()}{did[-1][1:]}"


def agent_label(entry_name: str, conf: dict) -> str:
    """Who ran it, for the cover, the caption band and the post: the model, that it is the lab's own, how deep it
    thought and whether proposals and reviewers ran beside it."""
    model = conf.get("label") or conf.get("model") or entry_name
    request = conf.get("request") or {}
    asked = (request.get("chat_template_kwargs") or {}).get("enable_thinking")
    if asked is None:                                   # nothing asked: what the model does by itself (Gemma-4: no thinking)
        asked = conf.get("thinks_unless_asked", True)
    depth = request.get("reasoning_effort") or ("full thinking" if asked else "no thinking")
    depth = depth if "thinking" in depth else f"{depth} thinking"
    ens = conf.get("ensemble") or {}
    beside = (f", {ens.get('proposals', 1)} proposals{' by vote' if ens.get('vote') else ''} + "
              f"{ens.get('reviewers', 0)} reviewers") if ens else ""
    return f"{model}, local ({depth}{beside})"


def read_run(run_dir: Path) -> dict:
    rows = [json.loads(line) for line in (run_dir / "transcript.jsonl").read_text().splitlines() if line.strip()]
    start, end = rows[0], next((r for r in reversed(rows) if r.get("kind") == "end"), None)
    if end is None:
        raise SystemExit(f"{run_dir} has no end: the run is not over (or was killed)")
    messages, tools, images, chapters, lifted = [], [], [], [], None
    for r in rows:
        t = r["unix_s"]
        if r.get("kind") == "model" and (r.get("content") or "").strip():
            messages.append({"t": t, "text": r["content"].strip()[:600]})
        if r.get("kind") == "review":
            messages.append({"t": t, "text": f"[reviewers] {r['objection']}"[:600]})
        if r.get("kind") != "tool":
            continue
        args, name = r.get("arguments") or {}, r["name"]
        began = t - float(r.get("seconds") or 0)
        code = str(args.get("code") or "")
        shown = "(running code)" if name == "run_python" else f"hub tool {name}"
        tools.append({"t": began, "text": shown, "apis": apis(code) if code else [name]})
        stage = stage_of(name, code)
        if stage and "NOT RUN YET" not in r.get("result", "") and (not chapters or chapters[-1]["title"] != stage):
            chapters.append({"start": began, "title": stage, "status": "", "next": ""})
        if stage and stage.startswith("Lifting") and "Traceback" not in r.get("result", ""):
            lifted = began + 0.45 * float(r.get("seconds") or 0)             # the thing is up: the cover's moment
        for picture in r.get("pictures") or []:
            if name in ("marks", "look") and args.get("camera"):
                images.append({"t": t, "camera": args["camera"], "path": str(run_dir / picture), "label": f"{name}: {args.get('text') or args['camera']}"})
    return {"start": start, "end": end, "messages": messages, "tools": tools, "images": images, "chapters": chapters,
            "lifted": lifted}


def apis(code: str) -> list[str]:
    """The lab's functions a script called, as people would name them."""
    found = re.findall(r"\b(rct\.run\([^,]+,\s*[\"'](\w+)[\"']|tic\.\w+|grip_cap\.\w+|arm\.(?:move_by|move_path|grip|park|go_zero|go_home))", code)
    names = []
    for whole, phase in found:
        last = whole.rsplit(".", 1)[-1]
        if not phase and (last.isupper() or last.startswith("_")):     # a constant or a private helper: not an API
            continue
        names.append(f"right_capped_tube {phase}" if phase else whole.replace("tic.", "tip_in_cameras.").replace("arm.", "Arm."))
    return list(dict.fromkeys(names))[:6]


def arm_of(start: dict, place: dict, task: dict) -> str | None:
    """The arm the run used, as its own record says. The task's place file names the arm of the place it usually
    runs at; a run with --place elsewhere (the right table's place file) used another: 2026-12-11 every right-table
    run of move_microtube_to_hole_grid was drawn from the left table's arm and cameras."""
    return start.get("arm") or place.get("arm") or task.get("arm")


def own_check(run_dir, task: dict, arm: str | None) -> dict:
    """The task's own measurement of a run, as the bench judged it: held_lift with the gripper's full opening, so that a
    rule's jaw-width band counts. Without it (until 2026-12-11 23:10) a lying tube carried off the rack (22:33) and a
    tube that slipped out of a 13.6 mm close (22:50) were drawn as a success and a partial one while the bench said
    fail ("no close stopped within the object's 9-12 mm")."""
    import run as bench
    if not task.get("held_lift"):
        return {"ok": True, "why": ""}
    return bench.held_lift(str(run_dir), task["held_lift"], opening_m=bench._opening_m(arm or task.get("arm")))


def verdict_of(run_dir, task: dict) -> dict:
    """What the run's own check printed about the outcome, as the bench reads it (bench.printed_verdict); {} for a
    task that asks for none. A printed fail draws the run as failed, whatever its report says."""
    import run as bench
    if not task.get("printed_verdict"):
        return {}
    return bench.printed_verdict(str(run_dir), task["printed_verdict"])


def correction_of(run_dir) -> dict | None:
    """A later row of results.jsonl that judged this run again (bench.correct), or None. 2026-12-12 01:23: Gemma's
    report said the tube stood in its new hole and its hold and lift were real, so the video was drawn as a success;
    no tube stood anywhere (checked on front and side), and the correction made then did not reach the video."""
    import run as bench
    try:
        lines = bench.RESULTS.read_text().splitlines()
    except OSError:
        return None
    found = None
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if rec.get("corrects") and Path(rec["corrects"]).resolve() == Path(run_dir).resolve():
            found = rec
    return found


def job_for(run_dir: Path, hold: bool = False, hold_unless_fail: bool = False) -> dict:
    from hub import identity, videos
    import run as bench
    run_dir = run_dir.resolve()
    got = read_run(run_dir)
    label = run_dir.name.split("-bench-", 1)[-1]                       # <task>-<entry>
    tasks = bench.tasks() if hasattr(bench, "tasks") else {}
    task_name = next((n for n in sorted(tasks, key=len, reverse=True) if label.startswith(n + "-")), label)
    entry = label[len(task_name) + 1:]
    task, conf = tasks.get(task_name, {}), bench.models().get(entry, {})
    place = bench.place_of(task) if task.get("place_file") else {}
    arm = arm_of(got["start"], place, task)
    end, judged, finished = got["end"], got["end"].get("judged") or {}, got["end"].get("finished") or {}
    own = own_check(run_dir, task, arm)
    ok = bool(judged.get("ok", True)) and bool(own.get("ok")) and finished.get("outcome") == "success"
    fix = correction_of(run_dir)
    said = verdict_of(run_dir, task)
    if said.get("ok") is False:                              # the run's own check printed fail
        ok, own = False, {"ok": False, "why": said["why"]}
    if fix is not None and fix.get("judged_ok") is False:   # checked afterwards and found not done: drawn as failed
        ok, own = False, {"ok": False, "why": fix.get("judged_why") or fix.get("why") or "judged again: not done"}
    report = f"The run's own report said: {finished.get('report') or 'nothing'}"
    if fix is not None:
        told = [f"Checked afterwards: {fix.get('judged_why') or fix.get('why')}", report]
    elif said.get("ok") is False:
        told = [f"The bench read the run's own check: {said['why']}", report]
    else:
        told = [finished.get("report") or "The run ended without a report."]
    agent = agent_label(entry, conf)
    video = task.get("video") or {}
    title = video.get("title") or (task.get("what") or task_name)[:80]
    result = "; ".join(x for x in (own.get("why"), judged.get("why")) if x)
    job = videos.build_job(got["start"].get("member") or identity.operator_member(), task_name, end["unix_s"], title=title,
                           summary=[f"{video.get('summary') or title + '.'} Run by a model served in the lab, with no cloud "
                                    f"service: {agent}. The hub's own measurement: {result or 'none'}."],
                           chapters=[{"start": got["start"]["unix_s"], "title": "Getting the arm ready", "status": "", "next": ""}] + got["chapters"],
                           result=told,
                           start=got["start"]["unix_s"], arms=[arm] if arm else None, pad_s=2.0,
                           look_back=[{"point": f"{end.get('steps')} steps, {end.get('model_s')} s of model time, "
                                                f"{sum(1 for m in got['messages'] if m['text'].startswith('[reviewers]'))} "
                                                f"objection(s) from the reviewers; errors: {end.get('errors') or 'none'}",
                                       "change": "nothing was changed because of this run (a bench run of a local model)"}])
    job.update(messages=got["messages"], tools=got["tools"],
               images=[im for im in got["images"] if im["camera"] in job["cameras"] and os.path.exists(im["path"])],
               agent=agent, outcome="success" if ok else ("partial" if own.get("ok") else "fail"), made_by="claude",
               session_file=str(run_dir / "transcript.jsonl"), **({"title_ja": video["title_ja"]} if video.get("title_ja") else {}),
               **({"hold_post": True} if hold else {}))
    if hold_unless_fail and job["outcome"] != "fail":
        job["hold_post"] = True                         # a success is posted after its pictures were looked at
    job["subtitle"] += f" · {agent}"
    if got["lifted"]:
        job["cover_t"] = got["lifted"]
    return job


from hub.videos import readable  # noqa: E402 - whether the recorder has finished an mp4


def wait_for_recordings(job: dict, max_wait_s: float = 2700.0, every_s: float = 60.0) -> list[str]:
    """Wait until every recording the video draws on is finished; what is still unreadable after max_wait_s.
    2026-12-10 (operator: 「動画こうやってなること増えた」): videos drawn right after a run showed "no picture" in all
    four panels for the run's last 10-25 minutes - the recordings of those minutes were still being written."""
    deadline = time.time() + max_wait_s
    while True:
        pending = [str(s["mp4"]) for srcs in (job.get("sources") or {}).values() for s in srcs
                   if s.get("mp4") and not readable(s["mp4"])]
        if not pending or time.time() >= deadline:
            return pending
        time.sleep(every_s)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run", type=Path, help="state/analysis/localagent/<run>")
    p.add_argument("--hold", action="store_true", help="draw it and keep it for a look (python3 hub/videos.py --post <id>)")
    p.add_argument("--hold-unless-fail", action="store_true",
                   help="post a failed run at once; keep a success or partial one for a look first")
    p.add_argument("--job-only", action="store_true", help="print the job and draw nothing")
    p.add_argument("--no-wait", action="store_true", help="draw now, even if a recording is still being written")
    a = p.parse_args(argv)
    from hub import videos
    job = job_for(a.run, a.hold, a.hold_unless_fail)
    if not a.job_only and not a.no_wait:
        still = wait_for_recordings(job)
        if still:
            print(json.dumps({"drawn_with_unfinished_recordings": still}), flush=True)
    if a.job_only:
        print(json.dumps({k: v for k, v in job.items() if k not in ("sources", "moving")}, indent=1, ensure_ascii=False, default=str)[:6000])
        return 0
    queued = videos.request(job)
    path = Path(queued["job"])
    held = json.loads(path.read_text())
    held["status"] = "drawing"                              # not "queued": the watcher leaves it to this process
    path.write_text(json.dumps(held, indent=1, ensure_ascii=False, default=str) + "\n")
    os.nice(19)                                             # the camera brokers and both tables' runs come first
    try:
        made = videos.render(path)
        held = json.loads(path.read_text())
        held.update(status="done")
    except Exception as exc:                                # noqa: BLE001 - said in the job, as the watcher does
        made = {"error": f"{type(exc).__name__}: {exc}"[:300]}
        held.update(status="failed", error=made["error"])
    path.write_text(json.dumps(held, indent=1, ensure_ascii=False, default=str) + "\n")
    print(json.dumps({"id": queued["queued"], "made": made}, ensure_ascii=False, default=str)[:1500])
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
