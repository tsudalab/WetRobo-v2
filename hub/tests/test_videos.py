"""Videos of what a run achieved and of what failed in it: what goes into one, where it is kept, which channel it
is posted to (hub/videos.py, hub/videomaker.py)."""
import json
import os
import re
import time
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import pytest  # noqa: E402

from hub import videos  # noqa: E402


@pytest.fixture
def state(tmp_path, monkeypatch):
    st = tmp_path / "state"
    for d in ("motion", "recordings/2026-12-02", "clips/c1", "videos/jobs"):
        (st / d).mkdir(parents=True)
    monkeypatch.setattr(videos, "STATE", st)
    monkeypatch.setattr(videos, "VIDEOS", st / "videos")
    monkeypatch.setattr(videos, "JOBS", st / "videos" / "jobs")
    monkeypatch.setattr(videos, "RUNS", st / "videos" / "runs")
    monkeypatch.setattr(videos, "INDEX", st / "videos" / "index.jsonl")
    monkeypatch.setattr(videos, "SEEN", st / "videos" / "outcomes_seen.json")
    from hub import reflect, videomaker
    monkeypatch.setattr(videomaker, "MAKERS", st / "videos" / "makers")
    monkeypatch.setattr(videomaker, "start", lambda *a, **k: pytest.fail("a test started Claude"))
    monkeypatch.setattr(reflect, "STATE", st / "reflect")
    monkeypatch.setattr(reflect, "LOOK_BACK_OUTCOMES", st / "reflect" / "look_back_outcomes.jsonl")
    return st


def test_frame_times_are_read_in_every_form(tmp_path):
    (tmp_path / "a.frames.json").write_text("[1.0, 2.0]")
    (tmp_path / "b.frames.json").write_text('{"unix_s": [3.0]}')
    (tmp_path / "c.frames.jsonl").write_text('{"unix_s": 4.0}\n{"unix_s": 5.0}\n')
    assert videos._times(tmp_path / "a.frames.json") == [1.0, 2.0]
    assert videos._times(tmp_path / "b.frames.json") == [3.0]
    assert videos._times(tmp_path / "c.frames.jsonl") == [4.0, 5.0]


def test_moves_become_intervals_and_close_ones_merge(state):
    T = 1796190000.0
    for t0, t1 in ((T + 100, T + 110), (T + 111, T + 120), (T + 200, T + 205)):
        (state / "motion" / f"arm3-{t0}").write_text(f'{{"unix_s": {t0}}}\n{{"unix_s": {t1}}}\n')
    assert videos.moving_intervals(["arm3"], 0, 1e12) == [[T + 100, T + 120], [T + 200, T + 205]]


def test_recordings_and_clips_that_overlap_are_sources(state):
    rec = state / "recordings" / "2026-12-02"
    (rec / "155128-front.mp4").write_bytes(b"x" * 5000)
    (rec / "155128-front.frames.json").write_text("[100.0, 200.0]")
    (state / "clips" / "c1" / "front.mp4").write_bytes(b"x" * 5000)
    (state / "clips" / "c1" / "front.frames.json").write_text("[500.0, 600.0]")
    found = videos.sources(["front", "side"], 150, 550)
    assert [s["from"] for s in found["front"]] == [100.0, 500.0] and "side" not in found


def test_a_codex_session_gives_messages_tools_and_images(tmp_path):
    img = tmp_path / "front_measure.png"
    img.write_bytes(b"png")
    lines = [
        {"timestamp": "2026-12-02T06:00:00Z", "payload": {"type": "message", "role": "assistant",
                                                           "content": [{"type": "output_text", "text": "Grasping the cap."}]}},
        {"timestamp": "2026-12-02T06:00:05Z", "payload": {"type": "function_call", "name": "exec", "arguments":
            json.dumps({"code": 'await tools.exec_command({cmd:"python carry/x/right_capped_tube.py --phase approach"})'})}},
        {"timestamp": "2026-12-02T06:00:09Z", "payload": {"type": "function_call", "name": "exec", "arguments":
            json.dumps({"code": f'await tools.view_image({{path:"{img}"}})'})}},
    ]
    f = tmp_path / "rollout.jsonl"
    f.write_text("\n".join(json.dumps(l) for l in lines) + "\n")
    t0 = videos._iso("2026-12-02T05:59:00Z")
    got = videos.read_session(f, t0, t0 + 600, ["front", "side"])
    assert got["messages"][0]["text"] == "Grasping the cap."
    assert "right_capped_tube" in got["tools"][0]["apis"]
    assert got["images"] == [{"t": t0 + 69, "camera": "front", "path": str(img), "label": "front_measure.png"}]


def test_default_chapters_end_at_each_reported_outcome():
    events = [{"t": 50.0, "kind": "fail", "text": "first try missed"}, {"t": 90.0, "kind": "success", "text": "standing"}]
    ch = videos.default_chapters(0.0, 100.0, events)
    assert [c["start"] for c in ch] == [0.0, 50.0] and ch[0]["next"] == "standing"


def test_the_announcement_is_one_japanese_line_that_names_no_member(monkeypatch):
    monkeypatch.setattr(videos, "_site_name", lambda: "bench9")
    m = {"id": "20261202-1600-labowner-tubes", "title": "Standing two tubes up", "member": "labowner", "task": "tubes",
         "start": 0.0, "end": 3600.0, "duration_s": 240.0, "speed": 5, "cameras": ["front", "side"],
         "chapters": ["Finding", "First tube"], "archive": "hub-state/videos/20261202-1600-labowner-tubes/"}
    text = videos.announcement(m)                       # a video from before outcomes were kept: a success
    assert text == "*成功動画：Standing two tubes up*（bench9、1970-01-01）"       # one line: kind, title, bench, day
    text = videos.announcement({**m, "outcome": "fail", "title_ja": "キャップを開ける"})
    assert text == "*失敗動画：キャップを開ける*（bench9、1970-01-01）"           # the maker's Japanese title
    assert videos.announcement({**m, "outcome": "partial"}).startswith("*一部成功の動画：")
    assert videos.announcement({**m, "agent": "Codex (gpt-6-astra)"}).endswith("、Codex (gpt-6-astra)）")

    assert "\n" not in text and "labowner" not in text
    assert not re.search(r"100\.\d+\.\d+\.\d+|tailscale|ts\.net", text, re.I)


def test_the_agent_is_named_with_the_model_its_session_names_most(tmp_path):
    codex = tmp_path / ".codex" / "sessions" / "rollout.jsonl"
    codex.parent.mkdir(parents=True)
    codex.write_text('{"type":"turn_context","payload":{"model":"gpt-6-astra"}}\n' * 3 + '{"model":"other"}\n')
    assert videos.agent_of(codex) == "Codex (gpt-6-astra)"
    claude = tmp_path / "claude.jsonl"
    claude.write_text('{"message": {"model": "<synthetic>"}}\n{"message": {"model": "claude-opus-5-5"}}\n')
    assert videos.agent_of(claude) == "Claude (claude-opus-5-5)"
    assert videos.agent_of(tmp_path / "missing.jsonl") == "Claude"


class Maker:
    """hub/videomaker as the watcher sees it: start a run, say which runs ended without queuing anything."""
    MAKERS = None

    def __init__(self, tmp):
        Maker.MAKERS = tmp
        tmp.mkdir(parents=True, exist_ok=True)
        self.started, self.ended = [], []

    def running(self):
        return self.started[-1] if self.started and not self.ended else None

    def start(self, t, member):
        rec = {"t": t, "member": member, "status": "running"}
        self.started.append(rec)
        return rec

    def finish_runs(self, queued_for):
        out = [r for r in self.ended if r["t"] not in queued_for and not r.get("handled")]
        for r in out:
            r["handled"] = True
        return out


def test_claude_makes_the_videos_of_a_run_whatever_its_outcome_and_a_plain_one_follows_if_it_queues_nothing(state, monkeypatch):
    # operator 2026-12-03: whoever's agent did the task, Claude on the operator's account makes its video;
    # operator 2026-12-06: of a run that failed too (what worked in it and what failed are cut apart)
    (state / "outcomes.jsonl").write_text(
        json.dumps({"unix_s": 500.0, "member": "ada", "task": "s", "outcome": "fail", "summary": "long ago"}) + "\n" +
        json.dumps({"unix_s": 1000.0, "member": "ada", "task": "t", "outcome": "partial", "summary": "half"}) + "\n" +
        json.dumps({"unix_s": 5000.0, "member": "ada", "task": "u", "outcome": "fail", "summary": "no"}) + "\n" +
        json.dumps({"unix_s": 5001.0, "member": "bea", "task": "v", "outcome": "gave_up", "summary": "stopped"}) + "\n")
    videos.SEEN.write_text(json.dumps({"since": 0}))
    maker = Maker(state / "videos" / "makers")
    monkeypatch.setattr(videos, "lease_window", lambda member, before, of_arms=None: (900.0, ["arm3"]))
    monkeypatch.setattr(videos, "build_job", lambda *a, **k: {"title": "t", "member": "ada", "end": 1000.0, "start": 880.0,
                                                               "cameras": ["front"]})
    assert videos.auto_requests(now=1000.0 + 10, maker=maker) == []          # too early: the look back may still run
    made = videos.auto_requests(now=1000.0 + videos.AUTO_AFTER_S + 1, maker=maker)
    assert made == [{"claude_making": 1000.0, "member": "ada"}]
    assert [r["t"] for r in maker.started] == [1000.0]       # not the failure from before failures were filmed
    maker.ended.append(maker.started[0])                                      # Claude's run ended, nothing queued
    made = videos.auto_requests(now=1000.0 + videos.AUTO_AFTER_S + 60, maker=maker)
    assert len(made) == 1 and made[0].get("queued")                          # the plain video instead
    assert json.loads(Path(made[0]["job"]).read_text())["outcome"] == "partial"   # posted by the reported outcome
    assert videos.auto_requests(now=1000.0 + videos.AUTO_AFTER_S + 120, maker=maker) == []   # once only
    maker.started.clear(), maker.ended.clear()
    made = videos.auto_requests(now=5001.0 + videos.AUTO_AFTER_S + 1, maker=maker)
    assert made == [{"claude_making": 5000.0, "member": "ada"}]              # the run that failed gets its videos
    assert [r["outcome"] for r in maker.started] == ["fail"]                 # and nothing for the one given up


def test_the_last_page_is_what_the_run_taught_and_what_it_changed(state, monkeypatch):
    from hub import reflect
    (state / "outcomes.jsonl").write_text(json.dumps({"unix_s": 1000.0, "member": "ada", "task": "t",
                                                      "outcome": "partial", "hindsight": "Measure the tip again."}) + "\n")
    monkeypatch.setattr(reflect, "changes", lambda: {"x": {"unit": "carry/tube", "summary": "seat measures the tip",
                                                           "session": "01a23bab-4e50"}})
    page = videos.default_look_back("ada", 900.0, 1000.0, "/x/rollout-2026-12-03T20-30-13-01a23bab-4e50.jsonl")
    assert page == [{"point": "Measure the tip again.", "change": "carry/tube: seat measures the tip"}]


def test_the_benchs_private_addresses_never_reach_a_video():
    text = "Open http://100.64.0.1:8090/analysis/labowner or https://firstbench.tail1234.ts.net:8090 beside you."
    out = videos._private(text)
    assert "100.127" not in out and "ts.net" not in out and out.count("(the bench's monitor page)") == 2
    assert videos._private("joint 100.5 degrees") == "joint 100.5 degrees"


def test_the_video_itself_goes_to_slack_when_there_is_a_bot_token(tmp_path, monkeypatch):
    from hub import slackpost
    video = tmp_path / "video.mp4"
    video.write_bytes(b"mp4")
    sent = {}
    monkeypatch.setattr(slackpost, "post_images", lambda text, files, channel=None: sent.update(
        text=text, files=files, channel=channel) or {"posted": True})
    monkeypatch.setattr(slackpost, "post_text", lambda text: sent.update(text=text, files=None) or {"posted": True})
    m = {"id": "v1", "title": "t", "member": "ada", "task": "x", "start": 0.0, "end": 60.0, "duration_s": 12.0,
         "speed": 5, "cameras": ["front"], "chapters": ["a"], "archive": "hub-state/videos/v1/", "video": str(video)}
    channels = {"slack_channel": "C1", "slack_video_channels": {"success": "CS", "fail": "CF"}}
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_bot_token": "xoxb-1", **channels})
    assert videos.post(m)["video_attached"] and sent["files"] == [str(video)]
    # operator 2026-12-06: what worked goes to one channel, what failed to another, none to the lab channel
    assert sent["channel"] == "CS" and sent["text"].startswith("*成功動画：")
    assert [videos.post({**m, "outcome": o}) and sent["channel"] for o in ("success", "partial", "fail")] == ["CS", "CS", "CF"]
    assert sent["text"].startswith("*失敗動画：")
    sent.clear()
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_webhook_url": "https://hooks.example/x"})
    out = videos.post(m)
    assert out["waiting_for_bot_token"] and not sent        # no text-only announcement
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_bot_token": "xoxb-1", "slack_channel": "C1"})
    assert videos.post(m)["waiting_for_bot_token"] and not sent      # no video channel named: it waits, the lab
    #                                                                  channel does not get it


def test_a_held_video_is_posted_once_a_token_is_set(tmp_path, monkeypatch):
    from hub import slackpost
    monkeypatch.setattr(videos, "VIDEOS", tmp_path)
    (tmp_path / "v1").mkdir()
    video = tmp_path / "v1" / "video.mp4"
    video.write_bytes(b"mp4")
    m = {"id": "v1", "title": "t", "member": "ada", "task": "x", "start": 0.0, "end": 60.0, "duration_s": 12.0,
         "speed": 5, "cameras": ["front"], "chapters": ["a"], "archive": "hub-state/videos/v1/", "video": str(video),
         "slack": dict(videos.WAITING)}
    (tmp_path / "v1" / "manifest.json").write_text(json.dumps(m))
    sent = []
    monkeypatch.setattr(slackpost, "post_images", lambda text, files, channel=None: sent.append(files) or {"posted": True})
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_webhook_url": "https://hooks.example/x"})
    assert videos.post_waiting() == [] and not sent
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_bot_token": "xoxb-1", "slack_channel": "C1"})
    assert videos.post_waiting() == [] and not sent          # a token, but no channel for videos yet
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_bot_token": "xoxb-1", "slack_channel": "C1",
                                                     "slack_video_channels": {"success": "CS", "fail": "CF"}})
    assert [d["id"] for d in videos.post_waiting()] == ["v1"] and sent == [[str(video)]]
    assert json.loads((tmp_path / "v1" / "manifest.json").read_text())["slack"]["video_attached"]
    assert videos.post_waiting() == []                       # once


def test_a_task_names_the_arms_it_used(monkeypatch):
    monkeypatch.setattr(videos, "lease_window", lambda member, end, of_arms=None: (end - 600, ["arm1", "arm2", "arm3", "arm4"]))
    monkeypatch.setattr(videos, "sources", lambda cameras, start, end: {})
    monkeypatch.setattr(videos, "outcome_events", lambda *a: [])
    monkeypatch.setattr(videos, "clip_events", lambda *a: [])
    job = videos.build_job("ada", "open a tube", 1000.0, arms=["arm2", "arm1"], cameras=["head"])
    assert job["arms"] == ["arm1", "arm2"] and "arm3" not in job["subtitle"]
    assert videos.build_job("ada", "x", 1000.0, cameras=["head"])["arms"] == ["arm1", "arm2", "arm3", "arm4"]


def test_the_lower_two_panels_are_the_hands_own_views(monkeypatch):
    """Operator, 2026-12-08: 「そっちのテーブルも下２つはwrist cameraの映像にして」. The right table has four fixed
    cameras; the cut to four panels had dropped both wrists."""
    from hub import registry
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {
        "a": {"name": "module3", "wrist_of": "arm1"}, "b": {"name": "module4", "wrist_of": "arm2"},
        "c": {"name": "head"}, "d": {"name": "phone5"}, "e": {"name": "realsense"}, "f": {"name": "laptop"}}})
    every = ["head", "phone5", "laptop", "realsense", "module3", "module4"]
    assert videos.panels(every) == ["head", "phone5", "module3", "module4"]
    assert videos.panels(["head", "phone5", "laptop", "realsense", "module3"]) == ["head", "phone5", "laptop", "module3"]
    assert videos.panels(["head", "phone5", "laptop", "realsense"]) == ["head", "phone5", "laptop", "realsense"]
    assert videos.panels(["front", "side", "module", "module2"]) == ["front", "side", "module", "module2"]
    # a job takes them so when it names no cameras; cameras that recorded nothing take no panel
    monkeypatch.setattr(videos, "lease_window", lambda member, end, of_arms=None: (end - 600, ["arm1"]))
    monkeypatch.setattr(videos, "cameras_for", lambda arms: every)
    monkeypatch.setattr(videos, "sources", lambda cameras, start, end: {c: [{"from": start, "to": end, "mp4": c}]
                                                                        for c in cameras if c != "module4"})
    monkeypatch.setattr(videos, "outcome_events", lambda *a: [])
    monkeypatch.setattr(videos, "clip_events", lambda *a: [])
    monkeypatch.setattr(videos, "moving_intervals", lambda arms, start, end: [])
    assert videos.build_job("ada", "x", 1000.0)["cameras"] == ["head", "phone5", "laptop", "module3"]
    assert videos.build_job("ada", "x", 1000.0, cameras=every)["cameras"] == ["head", "phone5", "laptop", "realsense"]


def test_holes_in_the_recording_are_found():
    srcs = [{"from": 0.0, "to": 100.0}, {"from": 101.0, "to": 200.0}, {"from": 260.0, "to": 300.0}]
    assert videos.holes(srcs, 0.0, 400.0) == [[200.0, 260.0], [300.0, 400.0]]       # 1 s between files is no hole
    assert videos.holes([], 10.0, 15.0) == []                                          # shorter than GAP_S


def test_a_hole_is_filled_with_the_agents_stills_and_said(tmp_path, monkeypatch):
    import cv2
    import numpy as np
    monkeypatch.setattr(videos, "STATE", tmp_path)
    monkeypatch.setattr(videos, "VIDEOS", tmp_path / "videos")
    shots = tmp_path / "analysis" / "ada"
    shots.mkdir(parents=True)
    t0 = 1796203500.0
    for k, t in enumerate((t0, t0 + 30)):
        cv2.imwrite(str(shots / f"snapshot-{int(t * 1e9)}-head.png"), np.full((480, 640, 3), 40 + 80 * k, np.uint8))
    made = videos.stills_source("head", "ada", [t0 + 10, t0 + 60], tmp_path / "out", rotate_cw=90)
    times = json.loads(Path(made["frames"]).read_text())
    assert made["stills"] == 2 and times[0] == t0 + 10 and times[-1] <= t0 + 60 and len(times) == 101
    cap = cv2.VideoCapture(made["mp4"])
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == len(times)
    assert videos.stills_source("phone5", "ada", [t0 + 10, t0 + 60], tmp_path / "out") is None   # no stills of it


def test_a_posted_video_goes_to_the_archive_with_its_raw_recordings(tmp_path, monkeypatch):
    from hub import offload
    monkeypatch.setattr(videos, "STATE", tmp_path)
    monkeypatch.setattr(videos, "VIDEOS", tmp_path / "videos")
    monkeypatch.setattr(videos, "JOBS", tmp_path / "videos" / "jobs")
    day = tmp_path / "recordings" / "20261202"
    day.mkdir(parents=True)
    (tmp_path / "videos" / "jobs").mkdir(parents=True)
    (tmp_path / "videos" / "v1").mkdir()
    sent = []
    monkeypatch.setattr(offload, "offload", lambda base, label, **kw: sent.append((Path(base).name, label,
                                                                                   kw.get("patterns"))) or {"sent": 1})
    (tmp_path / "videos" / "jobs" / "v2.json").write_text(json.dumps({"id": "v2", "status": "held", "start": 500.0,
                                                                     "end": 600.0}))
    monkeypatch.setattr(videos, "runs_not_filmed", lambda: [])
    monkeypatch.setattr(videos, "readable", lambda mp4: True)          # finished recordings
    job = {"sources": {"head": [{"mp4": str(day / "100000-head.mp4"), "from": 0.0, "to": 400.0},
                                {"mp4": str(day / "100700-head.mp4"), "from": 450.0, "to": 700.0},
                                {"mp4": str(tmp_path / "clips" / "x" / "head.mp4"), "from": 0.0, "to": 70.0}]}}
    out = videos.archive_made({"id": "v1"}, job)
    labels = {label: pats for _, label, pats in sent}
    assert labels["hub-state/videos/v1"] == ["*.mp4", "*.png"]
    assert labels["hub-state/recordings/20261202"] == ["100000-head.mp4"]          # not the clip, not v2's
    assert out["recordings_kept_for_other_videos"] == ["100700-head.mp4"]


def test_recordings_of_a_run_not_filmed_yet_stay(state, monkeypatch):
    """2026-12-08: the right table's Codex video took the recordings of a local run that ended ten minutes before:
    that run's video was drawn from stills. An arm held now, an outcome not filmed yet and a local run with no video
    job keep theirs."""
    from hub import leases
    now = 100000.0
    monkeypatch.setattr(leases, "all_leases", lambda: {"arm4": {"acquired_s": now - 300}})
    monkeypatch.setattr(videos, "lease_window", lambda member, before, of_arms=None: (before - 500, ["arm1"]))
    (state / "outcomes.jsonl").write_text(
        json.dumps({"unix_s": now - 1000, "member": "ada", "outcome": "partial"}) + "\n" +
        json.dumps({"unix_s": now - 2000, "member": "ada", "outcome": "success"}) + "\n")
    videos.SEEN.write_text(json.dumps({str(now - 2000): "claude"}))
    for name, first, last in (("run-a", now - 4000, now - 3000), ("run-b", now - 6000, now - 5000)):
        run = state / "analysis" / "localagent" / name
        run.mkdir(parents=True)
        (run / "transcript.jsonl").write_text(json.dumps({"unix_s": first}) + "\n" + json.dumps({"unix_s": last}) + "\n")
        os.utime(run / "transcript.jsonl", (now - 100, now - 100))
    (videos.JOBS / "b.json").write_text(json.dumps({"session_file": str(state / "analysis/localagent/run-b/transcript.jsonl")}))
    assert sorted(videos.runs_not_filmed(now)) == [(now - 4000, now - 3000), (now - 1500, now - 1000), (now - 300, now)]
    assert videos.runs_not_filmed(now + videos.UNFILMED_KEEP_S) == [(now - 300, now + videos.UNFILMED_KEEP_S)]


def test_a_video_is_posted_by_its_own_outcome_else_by_the_one_reported(tmp_path, monkeypatch):
    monkeypatch.setattr(videos, "STATE", tmp_path)
    rows = [{"unix_s": 1100.0, "member": "ada", "outcome": "fail", "summary": "cap not back on"},
            {"unix_s": 5000.0, "member": "bea", "outcome": "success", "summary": "other"}]
    (tmp_path / "outcomes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert videos.job_outcome({"start": 0.0, "end": 1000.0, "member": "ada"}) == "fail"     # reported just after
    assert videos.job_outcome({"start": 0.0, "end": 1000.0, "member": "cy"}) is None
    # the part of ada's failed run that worked is a success, whatever the run reported
    assert videos.job_outcome({"start": 0.0, "end": 600.0, "member": "ada", "outcome": "success"}) == "success"
    assert videos.VIDEO_OUTCOMES == ("success", "partial", "fail")
    site = {"slack_channel": "C1", "slack_video_channels": {"success": "CS", "fail": "CF"}}
    assert [videos.video_channel(site, o) for o in ("success", "partial", "fail", None)] == ["CS", "CS", "CF", "CS"]
    assert videos.video_channel({"slack_channel": "C1"}, "success") is None                  # never the lab channel


def _two_part_run(monkeypatch, t=2000.0):
    """ada's run that reported fail at t: the hub's facts of it, and nothing read from the bench."""
    from hub import videomaker
    monkeypatch.setattr(videomaker, "facts", lambda at: {
        "member": "ada", "task": "open_cap", "outcome": "fail", "session_record": None,
        "lease": {"from_unix": t - 1000.0, "arms": ["arm1", "arm2"]}})
    monkeypatch.setattr(videos, "lease_window", lambda member, before, of_arms=None: (t - 1000.0, ["arm1", "arm2"]))
    monkeypatch.setattr(videos, "sources", lambda cameras, start, end: {"head": [{"mp4": "x.mp4", "from": start, "to": end}]})
    monkeypatch.setattr(videos, "cameras_for", lambda arms: ["head"])
    monkeypatch.setattr(videos, "moving_intervals", lambda arms, start, end: [])
    monkeypatch.setattr(videos, "clip_events", lambda *a: [])
    hhmmss = lambda s: time.strftime("%H:%M:%S", time.localtime(s))
    return {"videos": [
        {"title": "Taking a tube out of its rack", "title_ja": "ラックからチューブを取り出す", "outcome": "success",
         "to": hhmmss(t - 400), "summary": "The holder lifts the tube out.",
         "chapters": [{"start": hhmmss(t - 900), "title": "Grasp", "status": "held", "next": "Lift"}],
         "result": "Out of the rack.", "look_back": [{"point": "p", "change": "c"}],
         "cover": {"at": hhmmss(t - 500), "camera": "head", "box": [0.2, 0.2, 0.5, 0.6]}},
        {"title": "Opening the cap", "title_ja": "キャップを開ける", "outcome": "fail", "from": hhmmss(t - 400),
         "summary": "The turner never reached the cap.", "result": ["Still capped.", "Put back afterwards."]}],
        "summary_ja": "*右テーブル：キャップ開け*\nチューブは取り出せた。キャップは開かなかった。"}


def test_a_run_is_cut_into_the_part_that_worked_and_the_part_that_failed(state, monkeypatch):
    # operator 2026-12-06: the tube came out of its rack (a success video), the cap did not open (a failure video)
    from hub import videomaker
    t = float(int(time.time()) - 3600)
    (state / "outcomes.jsonl").write_text(json.dumps({"unix_s": t, "member": "ada", "task": "open_cap", "outcome": "fail",
                                                      "summary": "cap not opened"}) + "\n")
    spec = _two_part_run(monkeypatch, t)
    made = videomaker.make(t, spec)
    worked, failed = (json.loads(Path(p).read_text()) for p in made["jobs"])
    assert made["queued"] == [worked["id"], failed["id"]] and worked["id"] != failed["id"]
    assert (worked["title"], worked["outcome"], worked["title_ja"]) == ("Taking a tube out of its rack", "success",
                                                                        "ラックからチューブを取り出す")
    assert (failed["title"], failed["outcome"]) == ("Opening the cap", "fail")
    assert worked["result"] == ["Out of the rack."] and failed["result"] == ["Still capped.", "Put back afterwards."]
    assert worked["end"] == failed["start"] == t - 400                   # cut where the next part begins, no margin
    assert worked["start"] == t - 1000 - videos.PAD_S and failed["end"] == t + videos.PAD_S    # the run's own ends
    assert worked["for_outcome"] == failed["for_outcome"] == t and (worked["part"], failed["part"]) == ([1, 2], [2, 2])
    assert worked["subtitle"].endswith("worked") and failed["subtitle"].endswith("did not work")
    assert worked["cover_t"] == t - 500 and worked["cover_zoom"] == [0.2, 0.2, 0.5, 0.6]
    assert [e["kind"] for e in failed["events"]] == ["fail"] and worked["events"] == []   # the report is in its part
    assert videos.job_outcome(worked) == "success"                       # though the run reported fail
    run = json.loads(Path(made["summary"]).read_text())
    assert run["videos"] == made["queued"] and run["text"].startswith("*右テーブル")
    # a video as it was written before the cut (one object, no outcome of its own): the whole run, as reported
    whole = json.loads(Path(videomaker.make(t, {"title": "Opening a tube", "summary": "s"})["jobs"][0]).read_text())
    assert (whole["outcome"], whole["start"], whole["end"]) == ("fail", t - 1000 - videos.PAD_S, t + videos.PAD_S)
    assert whole["cover_t"] == t                                         # the cover: the report, not the margin


def test_an_error_in_one_part_queues_nothing(state, monkeypatch):
    from hub import videomaker
    spec = _two_part_run(monkeypatch)
    spec["videos"][1]["outcome"] = "failed"
    with pytest.raises(ValueError, match="outcome"):
        videomaker.make(2000.0, spec)
    assert list(videos.JOBS.glob("*.json")) == [] and not videos.RUNS.exists()


def test_the_runs_summary_goes_to_the_lab_channel_once_its_videos_are_posted(state, monkeypatch):
    # operator 2026-12-06: only the summary goes to the lab channel
    from hub import slackpost
    said = []
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_bot_token": "xoxb-1", "slack_channel": "C1",
                                                     "slack_video_channels": {"success": "CS", "fail": "CF"}})
    monkeypatch.setattr(slackpost, "post_text", lambda text: said.append(text) or {"posted": True})
    monkeypatch.setattr(slackpost, "post_images", lambda *a, **k: pytest.fail("the lab channel gets words only"))
    for vid, outcome, posted in (("v1", "success", True), ("v2", "fail", False)):
        (state / "videos" / vid).mkdir()
        (state / "videos" / vid / "manifest.json").write_text(json.dumps({"id": vid, "outcome": outcome,
                                                                          "slack": {"posted": posted}}))
    videos.run_summary(2000.0, "ada", "*右テーブル*\nチューブは取り出せた。", ["v1", "v2"])
    assert videos.post_run_summaries(now=5000.0) == [] and said == []       # the failure video is not in Slack yet
    (state / "videos" / "v2" / "manifest.json").write_text(json.dumps({"id": "v2", "outcome": "fail",
                                                                       "slack": {"posted": True}}))
    assert [d["run"] for d in videos.post_run_summaries(now=5000.0)] == [2000.0]
    assert said == ["*右テーブル*\nチューブは取り出せた。\n動画：うまくいった部分は <#CS>、失敗した部分は <#CF> にあります。"]
    assert videos.post_run_summaries(now=9000.0) == [] and len(said) == 1    # once


def test_a_summary_that_did_not_go_through_is_tried_again_later(state, monkeypatch):
    from hub import slackpost
    answers = [{"posted": False, "error": "ratelimited"}, {"posted": True}]
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_video_channels": {"success": "CS"}})
    monkeypatch.setattr(slackpost, "post_text", lambda text: answers.pop(0))
    (state / "videos" / "v1").mkdir()
    (state / "videos" / "v1" / "manifest.json").write_text(json.dumps({"id": "v1", "outcome": "success",
                                                                       "slack": {"posted": True}}))
    videos.run_summary(2000.0, "ada", "うまくいった。", ["v1"])
    assert videos.post_run_summaries(now=5000.0)[0]["slack"]["posted"] is False
    assert videos.post_run_summaries(now=5000.0 + 30) == [] and len(answers) == 1       # not on every pass
    assert videos.post_run_summaries(now=5000.0 + videos.SUMMARY_RETRY_S + 1)[0]["slack"]["posted"] is True
    assert videos.summary_text({"text": "うまくいった。", "videos": ["v1"]}, {"slack_video_channels": {"success": "CS"}}) \
        == "うまくいった。\n動画は <#CS> にあります。"


def test_a_video_held_for_a_look_is_drawn_and_posted_only_when_told(state, monkeypatch):
    from hub import slackpost, taskvideo
    posts = []
    monkeypatch.setattr(videos, "complete_sources", lambda job: {})
    monkeypatch.setattr(taskvideo, "render", lambda job, out_dir: (Path(out_dir) / "video.mp4").write_bytes(b"mp4")
                        and {"duration_s": 3.0})
    monkeypatch.setattr(videos, "archive_made", lambda m, job: {"sent": 1})
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_bot_token": "xoxb-1", "slack_channel": "C1",
                                                     "slack_video_channels": {"success": "CS", "fail": "CF"}})
    monkeypatch.setattr(slackpost, "post_images", lambda text, files, channel=None: posts.append(channel)
                        or {"posted": True, "file_ids": ["F1"]})
    job = {"id": "v9", "title": "Opening the cap", "member": "ada", "start": 0.0, "end": 60.0, "outcome": "fail",
           "hold_post": True, "status": "queued", "chapters": []}
    path = videos.JOBS / "v9.json"
    path.write_text(json.dumps(job))
    m = videos.render(path)
    assert m["slack"] == {"posted": False, "held_for_a_look": True} and posts == [] and "archived" not in m
    assert json.loads(path.read_text())["status"] == "done"
    out = videos.post_made("v9")
    assert out["slack"]["posted"] and posts == ["CF"]
    assert json.loads((state / "videos" / "v9" / "manifest.json").read_text())["archived"] == {"sent": 1}
    assert videos.post_made("v9")["already_posted"] and posts == ["CF"]      # never twice


def test_an_outcome_reported_while_looking_back_gets_no_video(state, monkeypatch):
    # 2026-12-02/03: both look backs reported their code review as a success; the hub filmed and posted the
    # failed tube work twice.
    from hub import reflect
    now = time.time()
    mark = reflect._mark("s1")
    mark.parent.mkdir(parents=True)
    mark.write_text(json.dumps({"line": 0, "unix_s": now - 50, "member": "ada"}))
    (state / "outcomes.jsonl").write_text(
        json.dumps({"unix_s": now - 40, "member": "ada", "task": "t", "outcome": "fail", "summary": "the task"}) + "\n" +
        json.dumps({"unix_s": now - 30, "member": "ada", "task": "t_review", "outcome": "success", "summary": "review"}) + "\n")
    videos.SEEN.write_text(json.dumps({"since": 0}))
    monkeypatch.setattr(videos, "lease_window", lambda member, before, of_arms=None: (900.0, ["arm3"]))
    monkeypatch.setattr(videos, "build_job", lambda *a, **k: {"title": "t", "member": "ada", "end": now, "start": now - 60,
                                                               "cameras": ["front"]})
    later = now + videos.AUTO_AFTER_S + 1
    assert videos.auto_requests(now=later) == []                 # the look back is still open: wait
    code = 'await tools.mcp__wetrobo__report_outcome({agent:"ada",task:"t_review",outcome:"success"})'
    assert reflect.in_look_back("s1") and reflect.note_outcomes("s1", [code]) == ["t_review"]
    mark.write_text(json.dumps({**json.loads(mark.read_text()), "done_s": now}))
    assert videos.auto_requests(now=later) == []                 # about the look back: never filmed
    assert [e["text"] for e in videos.outcome_events(now - 100, now)] == ["the task"]   # nor the task's outcome


def test_a_sitting_is_one_table_when_one_member_ran_both_at_once(monkeypatch):
    from hub import leases, registry
    rows = [(1000.0, "arm1", "release"), (900.0, "arm1", "renew"), (500.0, "arm4", "release"),
            (300.0, "arm4", "acquire"), (100.0, "arm1", "acquire")]
    db = type("Db", (), {"execute": lambda self, *a: type("C", (), {"fetchall": lambda self: rows})()})()
    monkeypatch.setattr(leases, "connect", lambda: db)
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "table": "right"}, {"name": "arm2", "table": "right"},
                                                   {"name": "arm3", "table": "left"}, {"name": "arm4", "table": "left"}])
    assert videos.lease_window("ada", 1000.0) == (100.0, ["arm1"])
    rows[:] = rows[2:]
    assert videos.lease_window("ada", 600.0) == (300.0, ["arm4"])


def test_a_long_sitting_renewed_far_apart_is_still_one_sitting(monkeypatch):
    """2026-12-06: a two-hour run renewed its leases 30-38 minutes apart; the gaps were held, not between sittings."""
    from hub import leases, registry
    rows = [(7300.0, "arm2", "release"), (7296.0, "arm1", "release"), (5100.0, "arm1", "renew"), (5100.0, "arm2", "renew"),
            (2800.0, "arm1", "renew"), (2800.0, "arm2", "renew"), (1000.0, "arm1", "acquire"), (1000.0, "arm2", "acquire"),
            (-2000.0, "arm1", "release"), (-2600.0, "arm1", "acquire")]
    db = type("Db", (), {"execute": lambda self, *a: type("C", (), {"fetchall": lambda self: rows})()})()
    monkeypatch.setattr(leases, "connect", lambda: db)
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "table": "right"}, {"name": "arm2", "table": "right"}])
    assert videos.lease_window("ada", 7300.0) == (1000.0, ["arm1", "arm2"])      # not 7296, and not the earlier sitting


def test_back_to_back_sessions_are_separate_runs(monkeypatch, tmp_path):
    """Operator, 2026-12-06: a new Codex session after every success. The next one leases minutes after the last
    reported its outcome; its video must not take the last one in."""
    from hub import leases, registry, reflect
    rows = [(3000.0, "arm1", "release"), (1300.0, "arm1", "acquire"),
            (1150.0, "arm1", "release"), (100.0, "arm1", "acquire")]
    db = type("Db", (), {"execute": lambda self, *a: type("C", (), {"fetchall": lambda self: rows})()})()
    monkeypatch.setattr(leases, "connect", lambda: db)
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "table": "right"}])
    monkeypatch.setattr(videos, "STATE", tmp_path)
    monkeypatch.setattr(reflect, "look_back_outcome", lambda member, task, t: task == "looking back")
    (tmp_path / "outcomes.jsonl").write_text("\n".join(json.dumps(d) for d in [
        {"unix_s": 1200.0, "member": "ada", "task": "off the stage", "outcome": "success"},
        {"unix_s": 1250.0, "member": "bob", "task": "elsewhere", "outcome": "fail"},
        {"unix_s": 1400.0, "member": "ada", "task": "looking back", "outcome": "success"},
        {"unix_s": 3010.0, "member": "ada", "task": "onto the stage", "outcome": "success"}]) + "\n")
    assert videos.lease_window("ada", 3010.0) == (1300.0, ["arm1"])           # not 100: that run ended at 1200
    assert videos.lease_window("ada", 1200.0) == (100.0, ["arm1"])


def test_the_other_tables_outcome_does_not_cut_a_run_short(monkeypatch, tmp_path):
    """2026-12-08: one member ran both tables at once; the right table's outcome (1150) fell inside the left table's
    run (300-1400), which was then taken to begin at 1150, and the left outcome got no video at all."""
    from hub import leases, registry, reflect
    rows = [(1400.0, "arm4", "release"), (1140.0, "arm1", "release"), (500.0, "arm1", "acquire"), (300.0, "arm4", "acquire")]

    class Db:
        def execute(self, sql, params):
            got = [r for r in rows if r[0] <= params[-1]]
            return type("C", (), {"fetchall": lambda self: [(t, a, k)[:3 if "kind" in sql else 2] for t, a, k in got]})()

    monkeypatch.setattr(leases, "connect", lambda: Db())
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "table": "right"}, {"name": "arm4", "table": "left"}])
    monkeypatch.setattr(videos, "STATE", tmp_path)
    monkeypatch.setattr(reflect, "look_back_outcome", lambda member, task, t: False)
    (tmp_path / "outcomes.jsonl").write_text("\n".join(json.dumps(d) for d in [
        {"unix_s": 1150.0, "member": "ada", "task": "right", "outcome": "fail"},
        {"unix_s": 1410.0, "member": "ada", "task": "left", "outcome": "partial"}]) + "\n")
    assert videos.lease_window("ada", 1410.0) == (300.0, ["arm4"])
    assert videos.lease_window("ada", 1150.0) == (500.0, ["arm1"])


def test_a_video_of_the_other_table_does_not_cover_an_outcome(state, monkeypatch):
    """2026-12-08: the right table's video (arm1) was taken to cover the left table's outcome at the same time."""
    now = time.time()
    (state / "outcomes.jsonl").write_text(
        json.dumps({"unix_s": now - 40, "member": "ada", "task": "left", "outcome": "partial", "summary": "moved"}) + "\n")
    videos.SEEN.write_text(json.dumps({"since": 0}))
    videos.JOBS.mkdir(parents=True, exist_ok=True)
    (videos.JOBS / "right.json").write_text(json.dumps({"member": "ada", "start": now - 900, "end": now - 100,
                                                         "arms": ["arm1"]}))
    monkeypatch.setattr(videos, "lease_window", lambda member, before, of_arms=None: (now - 1000, ["arm4"]))
    started = []
    maker = type("M", (), {"finish_runs": staticmethod(lambda seen: []), "running": staticmethod(lambda: False),
                           "start": staticmethod(lambda t, member: started.append(t) or {}),
                           "MAKERS": state / "makers"})
    (state / "makers").mkdir()
    later = now + videos.AUTO_AFTER_S + 1
    assert videos.auto_requests(now=later, maker=maker) == [{"claude_making": now - 40, "member": "ada"}]
    assert started == [now - 40]


def test_someone_else_taking_the_arm_ends_the_run_before(monkeypatch, tmp_path):
    """2026-12-08: local models' bench runs (no outcome reported) and Codex sessions took turns on arm1 under one
    member; a Codex run's sitting went back nine hours through all of them. Each bench run begins with the harness
    holding the arm; a helper script held it as another holder too."""
    from hub import leases, registry, reflect
    rows = [(5000.0, "arm1", "release", "ada"), (4500.0, "arm1", "acquire", "ada"),             # the Codex run
            (4400.0, "arm1", "release", "claude"), (4300.0, "arm1", "acquire", "claude"),       # a helper script
            (4200.0, "arm1", "release", "ada"), (3900.0, "arm1", "acquire", "ada"),             # a bench run ...
            (3880.0, "arm1", "release", "localagent harness"), (3800.0, "arm1", "acquire", "localagent harness")]
    db = type("Db", (), {"execute": lambda self, *a: type("C", (), {"fetchall": lambda self: rows})()})()
    monkeypatch.setattr(leases, "connect", lambda: db)
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "table": "right"}])
    monkeypatch.setattr(videos, "STATE", tmp_path)
    monkeypatch.setattr(reflect, "look_back_outcome", lambda member, task, t: False)
    assert videos.lease_window("ada", 5010.0) == (4500.0, ["arm1"])
    # someone taking the arm after the run's last use of it and before its outcome does not hide the run
    rows.insert(0, (5005.0, "arm1", "acquire", "claude"))
    assert videos.lease_window("ada", 5010.0) == (4500.0, ["arm1"])


def test_an_outcome_names_its_arms_and_its_run_is_found_by_them(monkeypatch, tmp_path):
    """2026-12-08, the two tables at once: the member's last lease event before the right table's outcome can be the
    left table's renew; the outcome's own arms say which run it ends, and the other run's marks and outcome are
    not this video's."""
    from hub import leases, registry, reflect
    rows = [(1195.0, "arm4", "renew", "ada"), (1140.0, "arm1", "release", "ada"), (500.0, "arm1", "acquire", "ada"),
            (300.0, "arm4", "acquire", "ada")]
    db = type("Db", (), {"execute": lambda self, *a: type("C", (), {"fetchall": lambda self: rows})()})()
    monkeypatch.setattr(leases, "connect", lambda: db)
    monkeypatch.setattr(registry, "arms", lambda: [{"name": "arm1", "table": "right"}, {"name": "arm4", "table": "left"}])
    monkeypatch.setattr(videos, "STATE", tmp_path)
    monkeypatch.setattr(reflect, "look_back_outcome", lambda member, task, t: False)
    (tmp_path / "outcomes.jsonl").write_text("\n".join(json.dumps(d) for d in [
        {"unix_s": 1100.0, "member": "ada", "task": "left", "outcome": "partial", "arms": ["arm4"], "summary": "L"},
        {"unix_s": 1200.0, "member": "ada", "task": "right", "outcome": "fail", "arms": ["arm1"], "summary": "R"}]) + "\n")
    assert videos.lease_window("ada", 1200.0)[1] == ["arm4"]                          # by the last event: the wrong run
    assert videos.lease_window("ada", 1200.0, ["arm1"]) == (500.0, ["arm1"])          # by the outcome's arms: its own
    assert [e["text"] for e in videos.outcome_events(0, 2000, "ada", ["arm1"])] == ["R"]
    assert [e["text"] for e in videos.outcome_events(0, 2000, "ada")] == ["L", "R"]
    clip = tmp_path / "clips" / "c1"
    clip.mkdir(parents=True)
    (clip / "label.json").write_text(json.dumps({"event_unix_s": 1000.0, "kind": "collision", "by": "ada", "arm": "arm4",
                                                 "summary": "the rack shifted"}))
    assert videos.clip_events(0, 2000, "ada", ["arm1"]) == []
    assert [e["text"] for e in videos.clip_events(0, 2000, "ada", ["arm4"])] == ["the rack shifted"]
    assert videos.job_outcome({"start": 400.0, "end": 1150.0, "member": "ada", "arms": ["arm1"]}) == "fail"


def test_a_recording_of_one_frame_has_one_time(tmp_path):
    from hub import taskvideo
    (tmp_path / "one.frames.jsonl").write_text('{"unix_s": 1796536000.5}\n')
    assert taskvideo.frame_times(tmp_path / "one.frames.jsonl") == [1796536000.5]


def test_the_cross_shows_all_of_its_text():
    from hub import taskvideo
    long = ("First oblique approach displaced the fallen capped tube toward the microscope; it remains lying, outside "
            "the fingers. Other tubes and camera module appear unchanged, and the rack did not move.")
    size, lines, bw, bh = taskvideo.stamp_layout(long, taskvideo.GRID_H - 20)
    assert " ".join(lines).split() == long.split()                 # every word, no ellipsis
    assert not any("\u2026" in ln for ln in lines)
    assert bh <= taskvideo.GRID_H - 20
    assert taskvideo.event_seconds(long) > taskvideo.EVENT_S        # and long enough on screen to read


def test_the_cover_zooms_on_the_decisive_moment():
    # operator 2026-12-03: 「表紙映像は、決定的な瞬間をズームして」
    import numpy as np
    from hub import taskvideo
    img = np.zeros((480, 640, 3), np.uint8)
    part, (left, top, w, h) = taskvideo.zoom(img, [0.3, 0.5, 0.5, 0.8], 4 / 3)
    assert abs(w / h - 4 / 3) < 0.02 and part.shape[:2] == (h, w)
    assert left <= 0.3 * 640 and left + w >= 0.5 * 640 and top <= 0.5 * 480 and top + h >= 0.8 * 480
    part, (left, top, w, h) = taskvideo.zoom(img, [0.9, 0.9, 1.0, 1.0], 4 / 3)      # at the edge: stays inside
    assert left + w <= 640 and top + h <= 480
    with pytest.raises(ValueError):
        taskvideo.normalize({"start": 0, "end": 10, "cameras": ["a"], "sources": {"a": []}, "cover_zoom": [0.5, 0, 0.2, 1]})


def test_the_maker_is_told_to_cut_the_run_and_to_write_the_summary():
    from hub import videomaker
    prompt = videomaker.PROMPT.format(member="ada", t=2000.0)               # its braces survive the formatting
    assert "python3 hub/videomaker.py facts 2000.0" in prompt and '{"videos": [...], "summary_ja": "..."}' in prompt
    for word in ('"outcome": "success", "partial" or "fail"', '"title_ja"', '"from", "to"', "Cut the run into parts"):
        assert word in prompt
    assert "#" not in prompt                    # no site's channel is named in it: the hub adds where the videos are


def test_wrist_cameras_always_get_a_panel(monkeypatch):
    # 2026-12-07: the first left-table video kept four panels and cut arm4's wrist camera
    from hub import recorder, registry, vision
    cams = {"left": ["front", "side", "orbbec", "module", "module2"],
            "right": ["head", "phone5", "realsense", "laptop", "extra", "module3", "module4"]}
    tables = {"arm1": "right", "arm2": "right", "arm3": "left", "arm4": "left"}
    monkeypatch.setattr(recorder, "_tables", lambda: tables)
    monkeypatch.setattr(recorder, "cameras_for", lambda leases: sorted({c for l in leases for c in cams[tables[l["arm"]]]}))
    monkeypatch.setattr(vision, "calibrated_arms", lambda c: {"front": ["arm3"], "head": ["arm1"]}.get(c, []))
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {
        "a": {"name": "module", "wrist_of": "arm3"}, "b": {"name": "module2", "wrist_of": "arm4"},
        "c": {"name": "module3", "wrist_of": "arm1"}, "d": {"name": "module4", "wrist_of": "arm2"}}})
    monkeypatch.setattr(registry, "table_cameras", lambda t: cams["left"] if t == "left" else None)
    # the left table's default set is kept whole
    assert videos.cameras_for(["arm3", "arm4"]) == ["front", "orbbec", "side", "module", "module2"]
    # no default: four fixed cameras, calibrated first, and both wrists after them
    assert videos.cameras_for(["arm1", "arm2"]) == ["head", "extra", "laptop", "phone5", "module3", "module4"]


def test_a_camera_marked_out_of_videos_is_left_out(monkeypatch):
    # operator 2026-12-07: "the Orbbec camera need not be in the videos"
    from hub import recorder, registry, vision
    monkeypatch.setattr(recorder, "_tables", lambda: {"arm3": "left"})
    monkeypatch.setattr(recorder, "cameras_for", lambda leases: ["front", "module", "orbbec", "side"])
    monkeypatch.setattr(vision, "calibrated_arms", lambda c: ["arm3"] if c in ("front", "orbbec", "side") else [])
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {
        "a": {"name": "module", "wrist_of": "arm3"}, "o": {"name": "orbbec", "in_videos": False}}})
    monkeypatch.setattr(registry, "table_cameras", lambda t: ["front", "side", "orbbec", "module"])
    assert videos.cameras_for(["arm3"]) == ["front", "side", "module"]


def test_a_maker_s_draft_files_and_a_record_being_written_do_not_stop_the_watcher(monkeypatch, tmp_path):
    """2026-12-10: finish_runs read every *.json in makers/, the drafts (.out.json, .spec.json) too; one still being
    written raised, and 141 passes of the watcher ended there without drawing anything."""
    from hub import videomaker
    makers = tmp_path / "makers"
    makers.mkdir()
    monkeypatch.setattr(videomaker, "MAKERS", makers)
    monkeypatch.setattr(videomaker, "_alive", lambda pid: False)
    (makers / "100.0.json").write_text(json.dumps({"t": 100.0, "pid": 1, "started_s": 0, "status": "running"}))
    (makers / "100.0.out.json").write_text("")                      # the maker is still writing it
    (makers / "100.0.spec.json").write_text("{")
    (makers / "200.0.json").write_text("")                          # a record caught mid-write
    plain = videomaker.finish_runs({100.0})
    assert plain == [] and json.loads((makers / "100.0.json").read_text())["status"] == "done"


def test_a_queued_video_waits_while_its_last_recording_is_still_being_written(monkeypatch):
    """2026-12-10: drawn as soon as its run ended, a video showed "no picture" in every panel for the last minutes."""
    monkeypatch.setattr(videos, "readable", lambda mp4: mp4 != "open.mp4")
    job = {"sources": {"head": [{"mp4": "closed.mp4"}, {"mp4": "open.mp4"}], "phone5": [{"mp4": "closed2.mp4"}]}}
    assert videos.unfinished_recordings(job) == ["open.mp4"]
    monkeypatch.setattr(videos, "readable", lambda mp4: True)
    assert videos.unfinished_recordings(job) == []


def test_a_recording_still_being_written_is_not_archived_with_the_video(tmp_path, monkeypatch):
    """2026-12-10: a video posted at 15:58 archived a recording begun at 15:51 that was still being written: the copy
    was cut short and, deleted here, the recorder's last minutes went into nothing."""
    from hub import offload
    monkeypatch.setattr(videos, "STATE", tmp_path)
    monkeypatch.setattr(videos, "VIDEOS", tmp_path / "videos")
    monkeypatch.setattr(videos, "JOBS", tmp_path / "videos" / "jobs")
    day = tmp_path / "recordings" / "20261210"
    day.mkdir(parents=True)
    (tmp_path / "videos" / "jobs").mkdir(parents=True)
    (tmp_path / "videos" / "v1").mkdir()
    sent = []
    monkeypatch.setattr(offload, "offload", lambda base, label, **kw: sent.append((label, kw.get("patterns"))) or {"sent": 1})
    monkeypatch.setattr(videos, "runs_not_filmed", lambda: [])
    monkeypatch.setattr(videos, "readable", lambda mp4: not str(mp4).endswith("155056-front.mp4"))
    job = {"sources": {"front": [{"mp4": str(day / "152056-front.mp4"), "from": 0.0, "to": 400.0},
                                 {"mp4": str(day / "155056-front.mp4"), "from": 400.0, "to": 700.0}]}}
    out = videos.archive_made({"id": "v1"}, job)
    assert dict(sent)["hub-state/recordings/20261210"] == ["152056-front.mp4"]
    assert "155056-front.mp4" in out["recordings_kept_for_other_videos"]


def test_a_clock_time_before_midnight_belongs_to_a_run_that_ended_after_it():
    """2026-12-12 00:07: a part's cover at 23:58:53 was put on the run's end date, a day after the run."""
    import datetime
    from hub import videomaker
    end = datetime.datetime(2026, 12, 12, 0, 7, 13).timestamp()
    assert videomaker._when("23:58:53", end) == datetime.datetime(2026, 12, 11, 23, 58, 53).timestamp()
    assert videomaker._when("00:01:00", end) == datetime.datetime(2026, 12, 12, 0, 1, 0).timestamp()
    late = datetime.datetime(2026, 12, 11, 23, 50).timestamp()
    assert videomaker._when("00:02:00", late) == datetime.datetime(2026, 12, 12, 0, 2, 0).timestamp()
    assert videomaker._when(123.0, end) == 123.0


def test_the_plain_clip_goes_under_a_video_whose_post_slack_did_not_place_at_once(tmp_path, monkeypatch):
    """Operator, 2026-12-16: 「一番よく見えている動画だけ文字とかもなしで投稿するように…反映されてないみたい」. Slack's
    upload answer carried no time stamp, so the clip for the thread was skipped without a word; and the cut itself
    took the job as it is on disk (no rotate_cw) and raised. Both ends are walked here: the stamp is found in the
    channel's history, and the job from disk is cut."""
    import cv2
    import numpy as np
    from hub import slackpost, taskvideo
    jobs, vids = tmp_path / "jobs", tmp_path / "videos"
    jobs.mkdir(); vids.mkdir()
    monkeypatch.setattr(videos, "JOBS", jobs)
    monkeypatch.setattr(videos, "VIDEOS", vids)
    mp4, times = tmp_path / "phone5.mp4", tmp_path / "phone5.frames.json"
    w = cv2.VideoWriter(str(mp4), cv2.VideoWriter_fourcc(*"mp4v"), 8, (64, 48))
    rng = np.random.default_rng(1)
    for _ in range(32):
        w.write(rng.integers(0, 255, (48, 64, 3), dtype=np.uint8))
    w.release()
    times.write_text(json.dumps([1000.0 + i / 8 for i in range(32)]))
    (jobs / "v1.json").write_text(json.dumps({"start": 1000.0, "end": 1004.0, "cameras": ["phone5"], "speed": 1.0,
                                              "sources": {"phone5": [{"mp4": str(mp4), "frames": str(times)}]}}))
    video = vids / "v1" / "video.mp4"
    video.parent.mkdir(); video.write_bytes(b"x")
    calls = []

    def fake_post_images(text, images, channel=None, asked_by="", thread_ts=None):
        calls.append({"images": [str(i) for i in images], "thread_ts": thread_ts})
        return {"posted": True, "images": 1, "error": None, "file_ids": ["F1"], "channel": channel, "ts": None}

    def fake_api(method, token, data, content_type=""):
        assert method == "conversations.history"
        return {"ok": True, "messages": [{"ts": "9.9", "files": [{"id": "F0"}]}, {"ts": "12.5", "files": [{"id": "F1"}]}]}

    monkeypatch.setattr(slackpost, "post_images", fake_post_images)
    monkeypatch.setattr(slackpost, "_api", fake_api)
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_bot_token": "t", "slack_video_channels": {"success": "CV"}})
    monkeypatch.setattr(videos, "_can_attach", lambda site, outcome=None: True)
    monkeypatch.setattr(videos, "video_channel", lambda site, outcome: "CV")
    out = videos.post({"id": "v1", "video": str(video), "outcome": "success", "title": "t", "end": 1004.0})
    assert out["ts"] == "12.5"
    assert out["raw_view"].get("posted") and out["raw_view"]["camera"] == "phone5", out["raw_view"]
    assert calls[1]["thread_ts"] == "12.5" and calls[1]["images"][0].endswith("raw-phone5.mp4")


def test_the_plain_clip_is_the_covers_yellow_box_when_the_cover_has_one(monkeypatch):
    """Slack, 2026-12-17, under the two-arm bottle-opening video: 「Headカメラだけの映像もください 表紙で黄色く
    囲ってあるところだけでOK」. The maker's cover (camera + box) is the view; the movement guess only without one."""
    from hub import taskvideo
    monkeypatch.setattr(taskvideo, "best_view", lambda job, wrists=frozenset(): "phone5")
    boxed = {"cameras": ["phone5", "head"], "cover_cameras": ["head", "phone5"], "cover_zoom": [0.2, 0.3, 0.6, 0.8]}
    assert videos.raw_view_choice(boxed) == ("head", [0.2, 0.3, 0.6, 0.8])
    assert videos.raw_view_choice(boxed, "head") == ("head", [0.2, 0.3, 0.6, 0.8])
    assert videos.raw_view_choice(boxed, "phone5") == ("phone5", None)       # another camera: whole picture
    from hub import registry
    monkeypatch.setattr(registry, "devices", lambda: {"cameras": {}})
    assert videos.raw_view_choice({**boxed, "cover_zoom": None}) == ("phone5", None)


def test_a_video_whose_post_cannot_be_found_says_the_clip_was_not_added(monkeypatch, tmp_path):
    from hub import slackpost
    video = tmp_path / "video.mp4"
    video.write_bytes(b"x")
    monkeypatch.setattr(slackpost, "post_images", lambda *a, **k: {"posted": True, "images": 1, "file_ids": ["F1"], "ts": None})
    monkeypatch.setattr(slackpost, "ts_of_file", lambda *a, **k: None)
    monkeypatch.setattr(slackpost, "_site", lambda: {})
    monkeypatch.setattr(videos, "_can_attach", lambda site, outcome=None: True)
    monkeypatch.setattr(videos, "video_channel", lambda site, outcome: "CV")
    out = videos.post({"id": "v1", "video": str(video), "outcome": "success", "title": "t", "end": 1004.0})
    assert out["posted"] and out["raw_view"]["posted"] is False and "where" in out["raw_view"]["error"]


def test_a_table_with_its_own_panels_shows_them_all_in_its_order(monkeypatch):
    """Operator, 2026-12-16: 「左テーブルで動画投稿するときはFoundationStereo の映像も出して5画面に」. The left table
    names five panels (devices.json "video_panels"); a table that names none keeps the four of 2026-12-08, and a
    left video whose depth picture was not recorded shows the four that were."""
    from hub import registry
    devices = {"cameras": {k: {"name": k, **({"wrist_of": "a"} if k.startswith("module") or k == "d405" else {})}
                           for k in ("front", "side", "module", "module2", "d405", "d405_fs", "head", "phone5",
                                     "module3", "module4", "realsense", "laptop")},
               "video_panels": {"left": ["front", "side", "module2", "d405", "d405_fs"]}}
    monkeypatch.setattr(registry, "devices", lambda: devices)
    left = ["front", "side", "d405", "d405_fs", "module", "module2"]
    assert videos.panels(left) == ["front", "side", "module2", "d405", "d405_fs"]
    assert videos.panels([c for c in left if c != "d405_fs"]) == ["front", "side", "module2", "d405"]
    assert videos.panels(["head", "laptop", "phone5", "realsense", "module3", "module4"]) == ["head", "laptop", "module3", "module4"]


def test_a_run_the_lab_wants_no_video_of_gets_none_and_no_plain_one_either(tmp_path, monkeypatch):
    """Operator, 2026-12-16: a task that only grasps a flask or tube and lifts it is not posted. The lab's notes
    (site/video_notes.md) reach the maker; its "no_video" answer queues nothing and stops the plain video."""
    from hub import videomaker
    monkeypatch.setattr(videomaker, "MAKERS", tmp_path / "makers")
    monkeypatch.setattr(videomaker, "NOTES", tmp_path / "video_notes.md")
    assert "lab's own notes" not in videomaker.prompt("ada", 1000.0)          # a site without notes: as before
    (tmp_path / "video_notes.md").write_text("- no video of a task that only grasps a tube and lifts it\n")
    said = videomaker.prompt("ada", 1000.0)
    assert "only grasps a tube" in said and '"no_video"' in said
    (tmp_path / "makers").mkdir()
    for t in (1000.0, 2000.0):
        (tmp_path / "makers" / f"{t}.json").write_text(json.dumps(
            {"t": t, "member": "ada", "status": "running", "pid": 2 ** 22 + 12345, "started_s": 0}))
    made = videomaker.make(1000.0, {"videos": [], "no_video": "five grasp-and-lift trials of a flask"})
    assert made["queued"] == [] and "grasp" in made["no_video"]
    plain = videomaker.finish_runs(set())
    assert [r["t"] for r in plain] == [2000.0]                                # only the run that said nothing
    assert json.loads((tmp_path / "makers" / "1000.0.json").read_text())["status"] == "no video wanted"


def test_a_call_through_a_stored_helper_names_the_unit_it_drives(tmp_path):
    """2026-12-17: the video of two bottle-cap cycles said "APIs in use: none" for 180 of 225 calls, while
    cap_cycle.py made every move: Codex had stored its helpers before the task and fed the program by stdin."""
    import datetime
    t0 = 1797514283.0

    def row(dt, name, text):
        stamp = datetime.datetime.fromtimestamp(t0 + dt, datetime.timezone.utc).isoformat().replace("+00:00", "Z")
        return json.dumps({"timestamp": stamp, "type": "response_item",
                           "payload": {"type": "custom_tool_call", "name": name, "input": text}})
    rows = [
        row(-900, "exec", "store('wet',`async(k,args={})=>(await tools['mcp__wetrobo__'+k](args)).content[0].text`);"
                          "store(\"sh\",`async(cmd)=>{let r=await tools.exec_command({cmd});text(r.output)}`);"
                          "store('start',`async()=>{let r=await tools.exec_command({cmd:load('run'),tty:true});store('sid',r.session_id)}`)"),
        row(-800, "exec", "store('ctl',`async(row)=>await tools.write_stdin({session_id:load('sid'),chars:JSON.stringify(row)})`);"
                          "store('move',`async(id,jaw)=>eval(load('ctl'))({action:'waypoint',id,jaw})`)"),
        row(-700, "exec", "store('run',`python cap/supported-cap-loop/scripts/cap_cycle.py --run r1`);await eval(load('start'))()"),
        row(-600, "exec", "await eval(load('sh'))(`python grasp/review-grasp-contact/scripts/contact_review.py x.json`)"),   # run to its end
        row(10, "exec", "await eval(load('move'))('lift',[567,4,386])"),
        row(20, "exec", "await eval(load('wet'))('snapshot_all',{arm:'arm2'})"),
        row(30, "write_stdin", "{}"),
        row(40, "exec", "text(1+1)"),
    ]
    f = tmp_path / "rollout.jsonl"
    f.write_text("\n".join(rows) + "\n")
    got = videos.read_session(f, t0, t0 + 600, ["head"])["tools"]
    assert [c["apis"] for c in got] == [["cap_cycle"], ["snapshot_all"], ["cap_cycle"], []]

