import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import video  # noqa: E402


def test_a_chapter_is_named_for_what_the_script_did():
    assert video.stage_of("marks", "") == "Finding it"
    assert video.stage_of("run_python", 'got = rct.run(config, "approach", out)') == "Reaching over it"
    assert video.stage_of("run_python", "over = grip_cap._to(arm, p)\ngot = grip_cap.grip_camera_height(arm, top, 34)") == \
        "Reaching over it, then closing on it"
    assert video.stage_of("run_python", "arm.move_by(*(up * 0.03))\nprint(grip_cap.release(arm))") == \
        "Lifting and holding, then letting go"
    assert video.stage_of("run_python", "print(1)") is None and video.stage_of("look", "") is None


def test_the_agent_is_named_with_its_model_and_how_it_was_run():
    conf = {"model": "qwen38-27b", "label": "Qwen3.8-27B", "request": {"reasoning_effort": "medium"}}
    assert video.agent_label("e", conf) == "Qwen3.8-27B, local (medium thinking)"
    assert video.agent_label("e", {**conf, "ensemble": {"proposals": 3, "reviewers": 3}}) == \
        "Qwen3.8-27B, local (medium thinking, 3 proposals + 3 reviewers)"
    assert video.agent_label("e", {"model": "m", "request": {"chat_template_kwargs": {"enable_thinking": False}}}) == \
        "m, local (no thinking)"
    assert video.agent_label("entry-name", {}) == "entry-name, local (full thinking)"
    assert video.agent_label("g", {"label": "Gemma-4 31B", "thinks_unless_asked": False}) == \
        "Gemma-4 31B, local (no thinking)"                  # 2026-12-11: a Gemma run was posted as full thinking


def test_only_the_labs_functions_are_named_as_apis():
    code = 'lean = grip_cap.lean_that_reaches("arm4", [top + up * grip_cap.HOVER_M])\nover = grip_cap._to(arm, p)\n' \
           'got = rct.run(config, "approach", out)\narm.move_by(0, 0, 0.03)\ncap = tic.point_of("arm4", "blue cap")'
    assert video.apis(code) == ["grip_cap.lean_that_reaches", "right_capped_tube approach", "Arm.move_by", "tip_in_cameras.point_of"]


def test_a_vote_among_the_proposals_is_named():
    conf = {"label": "Qwen3.8-27B", "request": {"reasoning_effort": "medium"},
            "ensemble": {"proposals": 5, "reviewers": 3, "vote": True}}
    assert video.agent_label("e", conf) == "Qwen3.8-27B, local (medium thinking, 5 proposals by vote + 3 reviewers)"


def test_the_drawing_waits_until_the_recordings_are_finished(monkeypatch):
    """2026-12-10: a video drawn right after its run showed "no picture" for the run's last minutes, because the
    recordings of those minutes were still being written (an mp4 is readable only once the recorder closes it)."""
    import video
    seen = {"n": 0}

    def readable(mp4):
        seen["n"] += 1
        return seen["n"] > 3                            # the last segment is finished on the second pass
    monkeypatch.setattr(video, "readable", readable)
    monkeypatch.setattr(video.time, "sleep", lambda s: None)
    job = {"sources": {"front": [{"mp4": "a.mp4"}, {"mp4": "b.mp4"}], "side": [{"mp4": "c.mp4"}]}}
    assert video.wait_for_recordings(job, max_wait_s=60, every_s=0) == []
    monkeypatch.setattr(video, "readable", lambda mp4: mp4 != "b.mp4")
    assert video.wait_for_recordings(job, max_wait_s=0, every_s=0) == ["b.mp4"]   # said, not drawn as nothing


def test_the_video_is_drawn_from_the_arm_the_run_used_not_the_tasks_usual_place():
    """2026-12-11: Gemma's run at the right table (--place ...right.json, arm1) was drawn from arm3's table."""
    assert video.arm_of({"arm": "arm1"}, {"arm": "arm3"}, {"arm": "arm3"}) == "arm1"
    assert video.arm_of({}, {"arm": "arm3"}, {"arm": "arm4"}) == "arm3"


def test_the_videos_verdict_counts_the_tasks_jaw_width_as_the_bench_does(tmp_path):
    """2026-12-11 22:33 / 22:50: lifts with the jaws at 13.1 and 13.6 mm (a lying tube; a slip) were drawn as a success
    and a partial one; the bench, which passes the gripper's opening, had said fail."""
    import json
    up = (0.0, 0.7071, 0.7071)
    rule = {"at_least_mm": 20, "width_mm": [9, 12]}
    for width_mm, held in ((13.6, False), (10.5, True)):
        samples = [{"ee": [0.3, 0.1 + 0.01 * k * up[1], 0.7 + 0.01 * k * up[2]], "holding": True,
                    "gripper": width_mm / 70.0} for k in range(4)]
        (tmp_path / "watched.json").write_text(json.dumps(samples))
        got = video.own_check(tmp_path, {"held_lift": rule, "arm": "arm3"}, "arm3")
        assert got["ok"] is held, got


def test_a_run_judged_again_as_not_done_is_drawn_as_failed(tmp_path, monkeypatch):
    """2026-12-12 01:23: the report said the tube stood in its new hole, the hold and lift were real, and the video was
    drawn as a success; a correction appended to results.jsonl (bench.correct) must reach the video."""
    import json
    import run as bench
    results = tmp_path / "results.jsonl"
    run_dir = tmp_path / "20261212-012315-bench-t-m"
    run_dir.mkdir()
    results.write_text(json.dumps({"run": str(run_dir), "judged_ok": True}) + "\n" +
                       json.dumps({"corrects": str(run_dir), "judged_ok": False, "judged_why": "no tube stood"}) + "\n")
    monkeypatch.setattr(bench, "RESULTS", results)
    assert video.correction_of(run_dir)["judged_why"] == "no tube stood"
    assert video.correction_of(tmp_path / "another") is None


def test_a_run_whose_own_check_printed_fail_is_drawn_as_failed(tmp_path):
    """The same run of 2026-12-12 01:23, without a correction by hand: the check's printed verdict decides."""
    task = {"printed_verdict": {"about": "new hole", "fail": "NO tube was found standing in the new hole"}}
    (tmp_path / "script_07.out.txt").write_text("VERDICT: NO tube was found standing in the new hole: the outcome is fail\n")
    assert video.verdict_of(tmp_path, task)["ok"] is False
    assert video.verdict_of(tmp_path, {}) == {}
