"""What people write on Slack to the bench, collected so that none of it goes unread.

Operator, 2026-12-10: 「何度言ってもslackのコメント拾ってくれないじゃん。再発防止」. Bench observations, corrections and
next steps arrive as replies under the videos and as messages in the bench's channels. Claude sessions kept
missing them: reading Slack was a habit to remember, and nothing woke a session when someone wrote.

Here, every message, thread reply and reaction a person leaves in the bench's channels is new until it has been
seen once. That covers the video channels and the lab channel (site.json `slack_video_channels`, `slack_channel`).

    python3 hub/slackinbox.py check              # print what is new (JSON lines) and remember it as seen
    python3 hub/slackinbox.py wait [--every 120] # block until something is new, print it, exit:
                                                 # a session runs this in the background, so the first comment wakes it
    python3 hub/slackinbox.py recent [--hours 24]  # everything people wrote lately, seen or not
    python3 hub/slackinbox.py baseline           # remember everything there now as seen (first start only)

Each new item also goes to state/slack_inbox.jsonl. Replying stays a person's or a session's own act, through
hub/slackpost.py `reply` (in the thread it is about).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SEEN = ROOT / "state" / "slack_inbox_seen.json"
INBOX = ROOT / "state" / "slack_inbox.jsonl"
LOOK_BACK_S = 3 * 24 * 3600.0        # threads under posts this old are still read for new replies


def channels(site: dict) -> dict[str, str]:
    """name -> channel id, for every channel the bench posts to."""
    out = {f"video-{k}": v for k, v in (site.get("slack_video_channels") or {}).items() if v}
    if site.get("slack_channel"):
        out["lab"] = site["slack_channel"]
    return out


def _person(m: dict) -> bool:
    return bool(m.get("user")) and not m.get("bot_id") and m.get("subtype") in (None, "thread_broadcast")


def scan(api, token: str, chans: dict[str, str], now: float, look_back_s: float = LOOK_BACK_S) -> list[dict]:
    """Every item people left in these channels within look_back_s: messages, thread replies, reactions."""
    items = []
    for name, ch in chans.items():
        hist = api("conversations.history", token, {"channel": ch, "oldest": f"{now - look_back_s:.6f}", "limit": 200})
        for m in hist.get("messages") or []:
            if _person(m):
                items.append({"key": f"{ch}:{m['ts']}", "kind": "message", "channel": name, "channel_id": ch,
                              "ts": m["ts"], "user": m["user"], "text": m.get("text", "")})
            for r in m.get("reactions") or []:
                for user in r.get("users") or []:
                    items.append({"key": f"{ch}:{m['ts']}:reaction:{r.get('name')}:{user}", "kind": "reaction",
                                  "channel": name, "channel_id": ch, "ts": m["ts"], "user": user,
                                  "text": f":{r.get('name')}: on: {(m.get('text') or '')[:120]}"})
            if int(m.get("reply_count") or 0) > 0:
                thread = api("conversations.replies", token, {"channel": ch, "ts": m["ts"], "limit": 200})
                for reply in (thread.get("messages") or [])[1:]:
                    if _person(reply):
                        items.append({"key": f"{ch}:{reply['ts']}", "kind": "reply", "channel": name,
                                      "channel_id": ch, "ts": reply["ts"], "thread_ts": m["ts"],
                                      "user": reply["user"], "text": reply.get("text", ""),
                                      "under": (m.get("text") or "")[:160]})
    return sorted(items, key=lambda i: float(i["ts"]))


def _seen() -> set:
    try:
        return set(json.loads(SEEN.read_text()))
    except (OSError, ValueError):
        return set()


def _remember(keys) -> None:
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    SEEN.write_text(json.dumps(sorted(_seen() | set(keys))))


def _api_and_token():
    from hub import slackpost
    site = slackpost._site()
    return slackpost._api, site.get("slack_bot_token"), site


def check(mark: bool = True, api=None, token=None, site=None, now: float | None = None) -> list[dict]:
    """The items not seen before; they are written to the inbox file and remembered as seen."""
    if api is None:
        api, token, site = _api_and_token()
    if not token:
        return [{"kind": "error", "text": "no slack_bot_token in site/registry/site.json: Slack cannot be read"}]
    seen = _seen()
    new = [i for i in scan(api, token, channels(site), now or time.time()) if i["key"] not in seen]
    if mark and new:
        INBOX.parent.mkdir(parents=True, exist_ok=True)
        with INBOX.open("a") as f:
            for i in new:
                f.write(json.dumps({**i, "found_s": round(time.time())}, ensure_ascii=False) + "\n")
        _remember(i["key"] for i in new)
    return new


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("what", choices=["check", "wait", "recent", "baseline"])
    p.add_argument("--every", type=float, default=120.0, help="wait: seconds between looks")
    p.add_argument("--hours", type=float, default=24.0, help="recent: how far back")
    a = p.parse_args(argv)
    if a.what == "recent":
        api, token, site = _api_and_token()
        for i in scan(api, token, channels(site), time.time(), a.hours * 3600):
            print(json.dumps(i, ensure_ascii=False))
        return 0
    if a.what == "baseline":
        api, token, site = _api_and_token()
        keys = [i["key"] for i in scan(api, token, channels(site), time.time())]
        _remember(keys)
        print(f"{len(keys)} items remembered as seen")
        return 0
    while True:
        try:
            new = check()
        except Exception as exc:                        # noqa: BLE001 - a network hiccup is not a reason to stop watching
            new = [] if a.what == "wait" else [{"kind": "error", "text": f"{type(exc).__name__}: {exc}"}]
        if new or a.what == "check":
            for i in new:
                print(json.dumps(i, ensure_ascii=False))
            return 0
        time.sleep(a.every)


if __name__ == "__main__":
    raise SystemExit(main())
