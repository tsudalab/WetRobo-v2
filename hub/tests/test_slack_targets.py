"""Named Slack targets with their own webhook (2026-11-10: on-site requests to #wetrobo-tsudalab)."""
import json, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import slackpost


def test_target_without_webhook_says_how_to_set_it(tmp_path):
    with patch.object(slackpost, "SECRET", tmp_path / "slack.json"):
        out = slackpost.post_text("hi", target="onsite")
    assert out["posted"] is False and "set-webhook --target onsite" in out["reason"]


def test_store_keeps_targets_apart(tmp_path):
    with patch.object(slackpost, "SECRET", tmp_path / "slack.json"):
        slackpost._store(slack_webhook_url="https://hooks.example/default")
        slackpost._store("onsite", slack_webhook_url="https://hooks.example/onsite")
        d = json.loads((tmp_path / "slack.json").read_text())
    assert d["slack_webhook_url"].endswith("default") and d["targets"]["onsite"]["slack_webhook_url"].endswith("onsite")


def test_target_token_posts_by_api_and_reads_answers(tmp_path):
    calls = []
    def fake_api(method, token, data, content_type=None):
        calls.append(method)
        if method == "chat.postMessage":
            return {"ok": True, "ts": "111.222"}
        if method == "reactions.get":
            return {"ok": True, "message": {"reactions": [{"name": "white_check_mark", "count": 1}]}}
        if method == "conversations.history":
            return {"ok": True, "messages": [{"user": "U2", "text": "done", "ts": "111.400"},
                                             {"bot_id": "B1", "text": "hub line", "ts": "111.350"}]}
        return {"ok": True, "messages": [{"ts": "111.222"}, {"user": "U1", "text": "moved it", "ts": "111.300"}]}
    with patch.object(slackpost, "SECRET", tmp_path / "slack.json"), patch.object(slackpost, "ASKS", tmp_path / "asks.jsonl"), \
         patch.object(slackpost, "_api", fake_api):
        slackpost._store("onsite", slack_bot_token="xoxb-test", slack_channel="C1")
        out = slackpost.ask("please move it")
        got = slackpost.open_asks()
    assert out["ts"] == "111.222" and calls[0] == "chat.postMessage"
    assert got[0]["reactions"][0]["name"] == "white_check_mark" and got[0]["replies"][0]["text"] == "moved it"
    assert [m["text"] for m in got[0]["after"]] == ["done"]


def test_wait_answer_returns_only_when_something_new_arrives():
    rounds = [[{"ts": "1", "reactions": [], "replies": [], "after": [{"ts": "1.5"}]}],
              [{"ts": "1", "reactions": [], "replies": [], "after": [{"ts": "1.5"}]}],
              [{"ts": "1", "reactions": [{"name": "white_check_mark", "count": 1}], "replies": [], "after": [{"ts": "1.5"}]}]]
    with patch.object(slackpost, "open_asks", lambda target="onsite": rounds.pop(0)):
        got = slackpost.wait_answer(every_s=0, max_s=5)
    assert got[0]["reactions"][0]["name"] == "white_check_mark"


def test_pause_moves_the_lab_channel_aside_and_keeps_named_targets(tmp_path, monkeypatch):
    secret = tmp_path / "slack.json"
    secret.write_text(json.dumps({"slack_webhook_url": "https://hooks.example/lab",
                                  "targets": {"onsite": {"slack_webhook_url": "https://hooks.example/onsite"}}}))
    monkeypatch.setattr(slackpost, "SECRET", secret)
    assert slackpost._move_default(True, "results under wraps")["paused"] is True
    stored = json.loads(secret.read_text())
    assert "slack_webhook_url" not in stored and stored["paused"]["aside"]["slack_webhook_url"].endswith("/lab")
    assert stored["targets"]["onsite"]["slack_webhook_url"].endswith("/onsite")
    out = slackpost.post_text("hello")
    assert out["posted"] is False and "paused" in out["reason"]
    assert slackpost._move_default(False)["paused"] is False
    assert json.loads(secret.read_text())["slack_webhook_url"].endswith("/lab")


# ---- the lab channel says nothing about the paper (operator, 2026-11-24) ----

import pytest


@pytest.mark.parametrize("line", [
    "論文の図を差し替えた", "Fig. 5 re-rendered with larger text", "Figure 3 and Fig. S1", "E3g archived to the cluster",
    "sealed run 20261111 finished", "密閉 run の結果", "the paper draft, section 2.2", "Materials Lab branch built",
    "Bio Lab timeline", "~/wetrobo_release/repo has two branches", "caption shortened", "ICRA deadline",
    "supplementary prompt", "公開用の repo"])
def test_lines_about_the_paper(line):
    assert slackpost.about_paper(line)


@pytest.mark.parametrize("line", [
    "カメラ `side` を校正してよいか", "configure the wrist camera", "figure out the jaw offset", "E2E test of the arm API",
    "sealed flask on the stage", "昇格申請 `p-12`（labowner）: skills/microscope-imaging-cycle/SKILL.md",
    "newspaper under the flask", "icra_like_name.py", "3D プリント部品の提案 `opaque grip band flask`",
    "COMPOSED_CYCLES.md — Supplement63456f with refreshable support", "Commit54f5 supplement0e0aca: optional reference"])
def test_lines_not_about_the_paper(line):
    assert not slackpost.about_paper(line)


def _lab_webhook(tmp_path, monkeypatch):
    secret = tmp_path / "slack.json"
    secret.write_text(json.dumps({"slack_webhook_url": "https://hooks.example/lab",
                                  "targets": {"onsite": {"slack_webhook_url": "https://hooks.example/onsite"}}}))
    monkeypatch.setattr(slackpost, "SECRET", secret)
    bench = slackpost._site                                   # these tests are about what a post says, on any bench:
    monkeypatch.setattr(slackpost, "_site",                   # not about a bench whose lab channel waits to be asked
                        lambda: {k: v for k, v in bench().items() if k != "slack_lab_channel_posts"})
    sent = []

    class Resp:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake_open(req, timeout=None):
        sent.append((req.full_url, json.loads(req.data)["text"]))
        return Resp()
    monkeypatch.setattr(slackpost.urllib.request, "urlopen", fake_open)
    return sent


DIGEST = ("# WetRobo 日次まとめ\n\n## 人の判断待ち\n\n- カメラ `side` を校正してよいか\n- 論文の Fig. 5 を確認\n\n"
          "## 記録された決定（方針）\n\n- [12] Only the successful sealed run goes into the paper\n\n"
          "## partnerlab の様子\n\n- 昇格 1 件\n")


def test_lab_channel_leaves_out_lines_about_the_paper_and_headings_left_empty(tmp_path, monkeypatch):
    sent = _lab_webhook(tmp_path, monkeypatch)
    out = slackpost.post_text(DIGEST)
    assert out == {"posted": True, "left_out_lines_about_the_paper": 2}
    url, text = sent[0]
    assert url.endswith("/lab") and "論文" not in text and "paper" not in text and "記録された決定" not in text
    assert text == "# WetRobo 日次まとめ\n\n## 人の判断待ち\n\n- カメラ `side` を校正してよいか\n\n## partnerlab の様子\n\n- 昇格 1 件\n"


def test_text_with_nothing_about_the_paper_goes_unchanged(tmp_path, monkeypatch):
    sent = _lab_webhook(tmp_path, monkeypatch)
    assert slackpost.post_text("line one\n\n\nline two") == {"posted": True}
    assert sent[0][1] == "line one\n\n\nline two"


def test_a_post_that_is_only_about_the_paper_is_not_sent(tmp_path, monkeypatch):
    sent = _lab_webhook(tmp_path, monkeypatch)
    out = slackpost.post_text("論文の原稿を更新")
    assert out["posted"] is False and out["left_out_lines_about_the_paper"] == 1 and sent == []
    out = slackpost.success("labowner", "paper figure", "Fig. 5 done", [])
    assert out["posted"] is False and sent == []


def test_named_targets_are_posted_as_written(tmp_path, monkeypatch):
    sent = _lab_webhook(tmp_path, monkeypatch)
    assert slackpost.post_text("firstbench: please plug the camera in for the paper run", target="onsite")["posted"] is True
    assert sent[0][0].endswith("/onsite") and "paper" in sent[0][1]


def test_a_members_success_is_queued_and_sent_by_the_operators_side(tmp_path, monkeypatch):
    """state/secrets is the operator's alone: a member's process cannot read the webhook, so it leaves the post
    in the queue, and the operator's side sends it."""
    from hub import slackpost
    monkeypatch.setattr(slackpost, "QUEUE", tmp_path / "queue")
    monkeypatch.setattr(slackpost, "_holds_secret", lambda: False)
    sent = []
    monkeypatch.setattr(slackpost, "post_images", lambda text, images: sent.append((text, images)) or {"posted": True})
    picture = tmp_path / "ok.jpg"
    picture.write_bytes(b"jpg")
    out = slackpost.success("hu", "cap turn", "it turned", [picture, tmp_path / "gone.jpg"])
    assert out["queued"] and not out["posted"] and sent == []
    assert slackpost.flush_queue() == [{"queued_by": "hu", "posted": True}]
    assert sent == [("*cap turn* — hu\nit turned", [str(picture)])] and list((tmp_path / "queue").iterdir()) == []


def test_paper_lines_stay_out_of_the_lab_channel_unless_the_operator_allowed_that_post(tmp_path, monkeypatch):
    from hub import slackpost
    sent = []
    monkeypatch.setattr(slackpost, "_site", lambda: {"slack_webhook_url": "https://hooks.example/x"})
    monkeypatch.setattr(slackpost, "ROOT", tmp_path)
    (tmp_path / "state").mkdir()

    class Reply:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *a): return False

    def fake(req, timeout=0):
        sent.append(__import__("json").loads(req.data)["text"]); return Reply()
    monkeypatch.setattr(slackpost.urllib.request, "urlopen", fake)
    text = "*How to keep your papers*\nUse ~/papers/<name>/ for a paper.\nThe arm moved."
    out = slackpost.post_text(text)
    assert out["left_out_lines_about_the_paper"] == 2 and "papers" not in sent[-1]
    out = slackpost.post_text(text, paper_lines_allowed_by="operator, 2026-12-02: announce the paper folders")
    assert sent[-1] == text and out["paper_lines_allowed_by"]
    assert "announce" in (tmp_path / "state" / "slack_paper_exceptions.jsonl").read_text()


def _uploads(monkeypatch, site, refuse=None):
    """Slack's upload calls, recorded; `refuse`: the error files.getUploadURLExternal answers with."""
    calls = []

    def fake_api(method, token, data, content_type=None):
        calls.append((method, json.loads(data) if isinstance(data, bytes) else data))
        if method == "files.getUploadURLExternal":
            return {"ok": False, "error": refuse} if refuse else {"ok": True, "upload_url": "https://files.example/u",
                                                                  "file_id": "F1"}
        return {"ok": True}

    class Reply:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(slackpost, "_site", lambda: site)
    monkeypatch.setattr(slackpost, "_api", fake_api)
    monkeypatch.setattr(slackpost.urllib.request, "urlopen", lambda req, timeout=0: Reply())
    return calls


def test_a_file_for_a_named_channel_goes_there_and_never_to_the_lab_channel_as_words(tmp_path, monkeypatch):
    # operator 2026-12-06: task videos have their own channels; the lab channel gets the summary only
    video = tmp_path / "video.mp4"
    video.write_bytes(b"mp4")
    calls = _uploads(monkeypatch, {"slack_bot_token": "xoxb-1", "slack_channel": "CLAB"})
    out = slackpost.post_images("a video", [video], channel="CVID")
    assert out["posted"] and out["channel"] == "CVID" and out["file_ids"] == ["F1"]
    assert calls[-1][0] == "files.completeUploadExternal" and calls[-1][1]["channel_id"] == "CVID"
    assert slackpost.post_images("a picture", [video])["channel"] == "CLAB"          # unnamed: the lab channel
    calls = _uploads(monkeypatch, {"slack_bot_token": "xoxb-1", "slack_channel": "CLAB"}, refuse="invalid_auth")
    out = slackpost.post_images("a video", [video], channel="CVID")
    assert out == {"posted": False, "images": 0, "channel": "CVID", "error": "invalid_auth"}
    assert [c[0] for c in calls] == ["files.getUploadURLExternal"]                   # no chat.postMessage anywhere
    calls = _uploads(monkeypatch, {"slack_channel": "CLAB", "slack_webhook_url": "https://hooks.example/lab"})
    assert slackpost.post_images("a video", [video], channel="CVID")["posted"] is False and calls == []


def test_the_lab_channel_takes_a_post_only_when_the_operator_asked(monkeypatch, tmp_path):
    """Operator, 2026-12-06: for now, post to the lab channel only when I say so."""
    sent = []
    site = {"slack_bot_token": "xoxb-test", "slack_channel": "CLAB", "slack_lab_channel_posts": "on_request"}
    monkeypatch.setattr(slackpost, "_site", lambda: dict(site))
    monkeypatch.setattr(slackpost, "ROOT", tmp_path)
    (tmp_path / "state").mkdir()
    monkeypatch.setattr(slackpost, "_api", lambda method, token, data, **kw: sent.append((method, data)) or {"ok": True, "ts": "1"})
    by_itself = slackpost.post_text("a run's summary")
    assert by_itself["posted"] is False and by_itself["on_request_only"] and "--asked-by" in by_itself["reason"]
    assert slackpost.post_images("a success", [])["posted"] is False and sent == []
    asked = slackpost.post_text("a run's summary", asked_by="operator, 2026-12-06: post the summary")
    assert asked["posted"] is True and sent[0][0] == "chat.postMessage" and sent[0][1]["channel"] == "CLAB"
    noted = (tmp_path / "state" / "slack_asked.jsonl").read_text()
    assert "post the summary" in noted and "a run's summary" in noted
    site.pop("slack_lab_channel_posts")                       # a bench without the setting posts as before
    assert slackpost.post_text("as before")["posted"] is True


def test_a_video_s_own_channel_does_not_wait_for_the_operator(monkeypatch, tmp_path):
    video = tmp_path / "video.mp4"
    video.write_bytes(b"0" * 10)
    calls = []
    site = {"slack_bot_token": "xoxb-test", "slack_channel": "CLAB", "slack_lab_channel_posts": "on_request"}
    monkeypatch.setattr(slackpost, "_site", lambda: dict(site))

    def api(method, token, data, **kw):
        calls.append(method)
        return {"ok": True, "upload_url": "http://127.0.0.1:9/none", "file_id": "F1"}
    monkeypatch.setattr(slackpost, "_api", api)
    monkeypatch.setattr(slackpost.urllib.request, "urlopen", lambda *a, **k: __import__("contextlib").nullcontext())
    out = slackpost.post_images("a video", [video], channel="CVIDEO")
    assert out["posted"] is True and out["channel"] == "CVIDEO" and "files.completeUploadExternal" in calls


def test_a_video_post_is_taken_back_in_its_own_channel():
    """2026-12-08: a video's file was deleted and its announcement stood on in the video channel."""
    calls = []
    def fake_api(method, token, data, content_type=None):
        calls.append((method, data.get("channel"), data.get("ts") or data.get("file")))
        return {"ok": True}
    with patch.object(slackpost, "_site", lambda: {"slack_bot_token": "x", "slack_channel": "CLAB"}), \
            patch.object(slackpost, "_api", fake_api):
        out = slackpost.delete(["F1"], ts="1.2", channel="CVIDEO")
        slackpost.delete(ts="3.4")
    assert out == {"files": {"F1": True}, "message": True}
    assert calls == [("files.delete", None, "F1"), ("chat.delete", "CVIDEO", "1.2"), ("chat.delete", "CLAB", "3.4")]


def test_a_wrong_fact_is_corrected_in_the_message_itself():
    """2026-12-08: a thread reply named the wrong tube; it is fixed in place, in the channel it was posted in."""
    calls = []
    def fake_api(method, token, data, content_type=None):
        calls.append((method, data.get("channel"), data.get("ts"), data.get("text")))
        return {"ok": True}
    with patch.object(slackpost, "_site", lambda: {"slack_bot_token": "x", "slack_channel": "CLAB"}), \
            patch.object(slackpost, "_api", fake_api):
        out = slackpost.edit("5.6", "50 mL", channel="CVIDEO")
    assert out == {"edited": True, "error": None}
    assert calls == [("chat.update", "CVIDEO", "5.6", "50 mL")]
