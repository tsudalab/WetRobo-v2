"""hub/feedback.py: a reply under a task video becomes one Claude Code run, then one answer in the thread."""
from __future__ import annotations

import json
import os
import time

import pytest

from hub import feedback, reflect


@pytest.fixture
def lab(tmp_path, monkeypatch):
    st = tmp_path / "state"
    monkeypatch.setattr(feedback, "STATE", st / "feedback")
    monkeypatch.setattr(feedback, "SEEN", st / "feedback" / "seen.json")
    monkeypatch.setattr(feedback, "ITEMS", st / "feedback" / "items")
    monkeypatch.setattr(feedback, "VIDEOS", st / "videos")
    monkeypatch.setattr(feedback, "ROOT", tmp_path)
    monkeypatch.setattr(reflect, "record_changes", lambda *a, **k: ["20261203-cap-two-arm-threaded-cap-abc1234"])
    (tmp_path / "workspaces" / "ada" / "work").mkdir(parents=True)
    v = st / "videos" / "20261202-185613-ada-opening"
    v.mkdir(parents=True)
    end = time.mktime((2026, 12, 2, 19, 0, 0, 0, 0, -1))
    (v / "manifest.json").write_text(json.dumps({"id": "20261202-185613-ada-opening", "title": "Opening a tube",
                                                 "member": "ada", "task": "open the tube", "end": end,
                                                 "chapters": ["Grasp the cap", "Unscrew from above"]}))
    return tmp_path


class Slack:
    """The channel as the bot sees it: one video post with replies; records what the hub posts."""
    def __init__(self, replies):
        self.replies, self.posted = replies, []

    def __call__(self, method, data):
        if method == "auth.test":
            return {"ok": True, "user_id": "UBOT"}
        if method == "conversations.history":
            return {"ok": True, "messages": [
                {"ts": "100.1", "user": "UBOT", "text": "*Video: Opening a tube* (ada, 2026-12-02)",
                 "reply_count": len(self.replies)},
                {"ts": "99.1", "user": "UPERSON", "text": "*Video: not the hub's* (ada, 2026-12-02)", "reply_count": 3}]}
        if method == "conversations.replies":
            return {"ok": True, "messages": [{"ts": data["ts"], "user": "UBOT"}] + self.replies}
        if method == "chat.postMessage":
            self.posted.append(data)
            return {"ok": True, "ts": f"200.{len(self.posted)}"}
        raise AssertionError(method)


def test_a_new_reply_starts_one_run_in_the_members_workspace_and_is_answered(lab):
    later = time.time() + 10
    slack = Slack([{"ts": f"{later:.1f}", "user": "UCOLLAB",
                    "text": "Near the end, letting go of the cap may make it roll off."}])
    started = []

    def start(item):
        started.append(item)
        open(item["output"], "w").write(json.dumps({"result": "Looked at the opening.\n\nREPLY: Changed "
                                                               "cap/two-arm-threaded-cap: it now checks while holding "
                                                               "before letting go."}) + "\n")
        return 2 ** 22 + 12345                                  # a pid that is not running
    feedback.SEEN.parent.mkdir(parents=True)
    feedback.SEEN.write_text(json.dumps({"since": later - 100}))
    out = feedback.check(api=slack, channel="C1", start=start)
    assert out == [{"started": f"{later:.1f}", "video": "20261202-185613-ada-opening"}]
    item = started[0]
    assert item["workdir"].endswith("workspaces/ada/work")
    assert "letting go of the cap" in item["prompt"] and "Unscrew from above" in item["prompt"]
    assert slack.posted[0]["thread_ts"] == "100.1"             # an acknowledgement under the video
    assert feedback.check(api=slack, channel="C1", start=start)[0]["status"] == "done"
    final = slack.posted[-1]
    assert final["thread_ts"] == "100.1" and final["text"].startswith("Changed cap/two-arm-threaded-cap")
    assert "Not yet run on the bench" in final["text"]
    assert feedback.check(api=slack, channel="C1", start=start) == []   # once only
    assert len(started) == 1


def test_replies_from_before_the_watcher_and_the_bots_own_are_left_alone(lab):
    slack = Slack([{"ts": "50.0", "user": "UCOLLAB", "text": "an old comment"},
                   {"ts": f"{time.time() + 5:.1f}", "user": "UBOT", "text": "Taking this as feedback"}])
    assert feedback.check(api=slack, channel="C1", start=lambda item: pytest.fail("started")) == []
    assert slack.posted == []


def test_one_run_at_a_time(lab):
    later = time.time() + 10
    slack = Slack([{"ts": f"{later:.1f}", "user": "U1", "text": "first"},
                   {"ts": f"{later + 1:.1f}", "user": "U2", "text": "second"}])
    feedback.SEEN.parent.mkdir(parents=True)
    feedback.SEEN.write_text(json.dumps({"since": later - 100}))
    started = []
    feedback.check(api=slack, channel="C1", start=lambda item: started.append(item) or os.getpid())
    assert len(started) == 1
    assert feedback.check(api=slack, channel="C1", start=lambda item: started.append(item) or os.getpid()) == \
        [{"waiting_for": f"{later:.1f}"}]                     # this process is alive: still running


def test_the_run_may_only_read_edit_test_and_commit():
    allowed = " ".join(feedback.ALLOWED_TOOLS)
    assert "pytest" in allowed and "git commit" in allowed
    for never in ("WebFetch", "WebSearch", "Bash(python3:", "Bash(curl", "Bash(git push", "mcp__"):
        assert never not in allowed


def test_only_the_reply_line_goes_to_slack():
    # 2026-12-03: the first run's whole final message was posted, its notes to itself included
    said = ('The comment just says "Yes", so there was nothing to act on.\n\n'
            'REPLY: Thanks! "Yes" does not point to a specific problem, so nothing changed.')
    assert feedback.reply_of(said) == 'Thanks! "Yes" does not point to a specific problem, so nothing changed.'
    assert feedback.reply_of("Notes.\n\n**Reply for the commenter:** Thanks, nothing changed.") == \
        "Thanks, nothing changed."
    assert "REPLY: " in feedback.PROMPT


def test_the_japanese_video_line_and_every_video_channel_are_read(tmp_path, monkeypatch):
    # 2026-12-07: the operator's replies under a failure video waited unanswered: the watcher knew only the old
    # English line and read only the lab channel, while videos had gone to channels of their own since 12-06
    assert feedback._line("*失敗動画：キャップを開ける*（firstbench、2026-12-07）") == ("キャップを開ける", None, "2026-12-07")
    assert feedback._line("*成功動画：ラックからチューブを取り出す*（benchx、2026-12-06）")[0] == "ラックからチューブを取り出す"
    assert feedback._line("*Video: Opening a tube* (ada, 2026-12-02)") == ("Opening a tube", "ada", "2026-12-02")
    assert feedback._line("*firstbench：12/7 の修正*") is None                      # a summary is not a video
    # since 2026-12-08 the line names the model after the day; matching stopped there and replies went unread
    assert feedback._line("*失敗動画：横倒しのボトルを胴体でつかみ、注ぐ動作をする*（firstbench、2026-12-10、Codex (gpt-6-astra)）") == \
        ("横倒しのボトルを胴体でつかみ、注ぐ動作をする", None, "2026-12-10")
    assert feedback._line("*成功動画：チューブを運ぶ*（firstbench、2026-12-10、Qwen3.8-27B, local (medium thinking, 3 proposals + 3 "
                          "reviewers)）")[0] == "チューブを運ぶ"
    videos = tmp_path / "videos" / "v1"
    videos.mkdir(parents=True)
    end = time.mktime(time.strptime("2026-12-07 16:48", "%Y-%m-%d %H:%M"))
    (videos / "manifest.json").write_text(json.dumps({"id": "v1", "title": "Opening the cap", "title_ja": "キャップを開ける",
                                                      "member": "ada", "end": end}))
    monkeypatch.setattr(feedback, "VIDEOS", tmp_path / "videos")
    assert feedback.manifest_for("*失敗動画：キャップを開ける*（firstbench、2026-12-07）")["id"] == "v1"
    from hub import slackpost
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_channel": "CLAB", "slack_video_channels": {
        "success": "COK", "fail": "CFAIL"}})
    assert feedback.channels() == ["CLAB", "COK", "CFAIL"]
