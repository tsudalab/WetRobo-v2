"""Nothing people write on Slack to the bench goes unread (operator, 2026-12-10: 「何度言ってもslackのコメント拾って
くれないじゃん。再発防止」)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from hub import slackinbox

SITE = {"slack_channel": "CLAB", "slack_video_channels": {"success": "COK", "fail": "CFAIL"}}
BOT = {"bot_id": "B1", "user": "UBOT"}


def fake_slack(history: dict, threads: dict):
    def api(method, token, data):
        if method == "conversations.history":
            return {"ok": True, "messages": history.get(data["channel"], [])}
        if method == "conversations.replies":
            return {"ok": True, "messages": threads.get((data["channel"], data["ts"]), [])}
        raise AssertionError(method)
    return api


@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch):
    monkeypatch.setattr(slackinbox, "SEEN", tmp_path / "seen.json")
    monkeypatch.setattr(slackinbox, "INBOX", tmp_path / "inbox.jsonl")


def test_a_reply_under_a_video_a_message_and_a_reaction_are_all_found_once():
    video = {**BOT, "ts": "100.1", "text": "*失敗動画：ボトル*", "reply_count": 1,
             "reactions": [{"name": "unamused", "users": ["UOP"], "count": 1}]}
    history = {"CFAIL": [video], "COK": [{"user": "UOP", "ts": "101.0", "text": "賢い"}], "CLAB": []}
    threads = {("CFAIL", "100.1"): [video, {"user": "UOP", "ts": "102.0", "text": "トレーごと手前に引いてから再挑戦"}]}
    api = fake_slack(history, threads)
    new = slackinbox.check(api=api, token="t", site=SITE, now=200.0)
    kinds = {(i["kind"], i["text"][:10]) for i in new}
    assert ("reply", "トレーごと手前に引い") in kinds and ("message", "賢い") in kinds
    assert any(i["kind"] == "reaction" and i["user"] == "UOP" for i in new)
    reply = next(i for i in new if i["kind"] == "reply")
    assert reply["thread_ts"] == "100.1" and reply["channel"] == "video-fail" and "ボトル" in reply["under"]
    assert slackinbox.check(api=api, token="t", site=SITE, now=200.0) == []          # seen once is enough
    assert len(slackinbox.INBOX.read_text().splitlines()) == len(new)


def test_the_bot_s_own_posts_and_joins_are_not_news():
    history = {"CLAB": [{**BOT, "ts": "1.0", "text": "summary"},
                        {"user": "UX", "subtype": "channel_join", "ts": "2.0", "text": "joined"}]}
    assert slackinbox.check(api=fake_slack(history, {}), token="t", site=SITE, now=10.0) == []


def test_a_new_reply_in_an_old_thread_is_found_after_the_rest_was_seen():
    video = {**BOT, "ts": "100.1", "text": "video", "reply_count": 1}
    threads = {("COK", "100.1"): [video, {"user": "UOP", "ts": "101.0", "text": "first"}]}
    history = {"COK": [video]}
    assert len(slackinbox.check(api=fake_slack(history, threads), token="t", site=SITE, now=200.0)) == 1
    threads[("COK", "100.1")].append({"user": "UOP", "ts": "150.0", "text": "second"})
    video["reply_count"] = 2
    new = slackinbox.check(api=fake_slack(history, threads), token="t", site=SITE, now=200.0)
    assert [i["text"] for i in new] == ["second"]


def test_without_a_bot_token_it_says_so_instead_of_staying_quiet():
    out = slackinbox.check(api=lambda *a: {}, token=None, site=SITE)
    assert out and out[0]["kind"] == "error"
