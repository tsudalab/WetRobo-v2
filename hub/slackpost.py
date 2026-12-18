"""Posting to the lab's Slack channel from the hub, with pictures.

Text goes through an incoming webhook or the bot token; pictures need the bot token
(files:write, chat:write), because the monitor's images live on the tailnet where
Slack cannot fetch them. Configure in site/registry/site.json:

    "slack_bot_token": "xoxb-...",        (a Slack app's bot token: chat:write, files:write)
    "slack_channel": "C0000000001",        (the lab channel, #summary-by-claude in google-robot)
    "slack_video_channels": {"success": "C...", "fail": "C..."}   (task videos: hub/videos.py; the bot must be a
                                           member of both)
    "slack_webhook_url": "https://hooks.slack.com/..."   (optional, text only)

A token or webhook is a secret: keep it in state/secrets/slack.json (mode 600, never
committed, never printed), entered at a terminal on firstbench without echo:

    python3 hub/slackpost.py set-webhook      # or set-token (bot token, needs a channel)

Values there override site/registry/site.json. Nothing here is required for the hub to
run; without configuration every call returns {"posted": False, "reason": ...}.

Other channels, even in another workspace, are named targets with their own webhook
(operator, 2026-11-10: what needs a person at firstbench goes, briefly, to #wetrobo-tsudalab
in your-workspace.slack.com):

    python3 hub/slackpost.py set-webhook --target onsite
    python3 hub/slackpost.py say --target onsite "firstbench: please ..."

The lab channel (google-robot) can be paused, for example while results are under wraps
(operator, 2026-11-12: "stop posting to google-robot for a while"). Pausing moves its webhook and token
aside inside the secret file, so every running process stops posting there at once (each call
re-reads the file); named targets such as onsite keep working:

    python3 hub/slackpost.py pause "why"
    python3 hub/slackpost.py resume

The lab channel says nothing about the paper (operator, 2026-11-24, on resuming the daily post:
"but write nothing about the paper"): its writing, its figures, the runs made for it, the code released
for it. A line that mentions any of these is left out of what is posted there, and so is a heading
left with nothing under it (without_paper). Named targets such as onsite are other channels and are
posted as written.
"""
from __future__ import annotations

import json
import os
import time
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


SECRET = ROOT / "state" / "secrets" / "slack.json"


def _site() -> dict:
    site = json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    try:
        site.update(json.loads(SECRET.read_text()))
    except (OSError, json.JSONDecodeError):
        pass
    return site


def _store(target: str | None = None, **values) -> None:
    import os
    SECRET.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = json.loads(SECRET.read_text())
    except (OSError, json.JSONDecodeError):
        current = {}
    if target:
        current.setdefault("targets", {}).setdefault(target, {}).update({k: v for k, v in values.items() if v})
    else:
        current.update({k: v for k, v in values.items() if v})
    fd = os.open(SECRET, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(current, fh)
    os.chmod(SECRET, 0o600)


def _api(method: str, token: str, data: dict | bytes, content_type: str = "application/x-www-form-urlencoded") -> dict:
    body = data if isinstance(data, bytes) else urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(f"https://slack.com/api/{method}", data=body,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": content_type})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())


ASKS = ROOT / "state" / "slack_asks.jsonl"


# What counts as "about the paper" in a line bound for the lab channel. Wide on purpose: a line left out
# by mistake costs a reader one item; a line let through is what the operator asked not to post.
PAPER = re.compile(
    r"論文|原稿|査読|キャプション|公開用|密閉 ?(?:run|ラン|実験|セッション)|"
    r"\bpapers?\b|manuscript|preprint|arxiv|camera[- ]ready|double[- ]blind|\bcaptions?\b|"
    r"\bsupplementary\b|\bsupplement(?:al)? (?:fig|table|material|video|text|note|prompt)|"
    r"\bfig(?:ure)?s?\.? ?(?-i:S)?\d|"
    r"\b(?:bio(?:logy)?|materials?) lab\b|biology-lab|materials-lab|wetrobo_paper|wetrobo_release|"
    r"sealed (?:run|session|experiment|tree|condition)s?|"
    r"(?-i:\bICRA\b|\bE[123][a-g]?\b)",
    re.I)


def about_paper(text: str) -> bool:
    return bool(PAPER.search(text or ""))


def without_paper(text: str) -> tuple[str, int]:
    """The text as the lab channel gets it: lines about the paper left out, and any "##" heading that is
    left with nothing under it. Returns the text and the number of lines left out."""
    lines = (text or "").splitlines()
    kept = [l for l in lines if not PAPER.search(l)]
    left_out = len(lines) - len(kept)
    if not left_out:
        return text, 0
    out = []
    for i, line in enumerate(kept):
        if line.startswith("##"):
            below = next((l for l in kept[i + 1:] if l.strip()), None)
            if below is None or below.startswith("#"):
                continue
        if not line.strip() and (not out or not out[-1].strip()):
            continue                                    # no doubled blank lines where something was taken out
        out.append(line)
    return ("\n".join(out).strip() + "\n") if any(l.strip() for l in out) else "", left_out


ON_REQUEST = "on_request"


def lab_channel_waits(site: dict, asked_by: str = "") -> dict | None:
    """Operator, 2026-12-06: for now the lab channel gets a post only when the operator says so (site.json:
    "slack_lab_channel_posts": "on_request"). What the hub would have posted by itself (a run's summary, a
    reported success, a queued post) is not sent, and the answer says so. A post the operator asked for names it
    (asked_by: who and their words; kept in state/slack_asked.jsonl). Named channels and targets are not this."""
    if site.get("slack_lab_channel_posts") != ON_REQUEST or asked_by.strip():
        return None
    return {"posted": False, "on_request_only": True,
            "reason": "the lab channel takes a post only when the operator asks for it (site.json "
                      "slack_lab_channel_posts; operator 2026-12-06): python3 hub/slackpost.py say \"...\" "
                      "--asked-by \"operator, <date>: <their words>\""}


def _note_asked(site: dict, asked_by: str, text: str) -> None:
    if site.get("slack_lab_channel_posts") == ON_REQUEST and asked_by.strip():
        with (ROOT / "state" / "slack_asked.jsonl").open("a") as f:
            f.write(json.dumps({"unix_s": round(time.time()), "asked_by": asked_by.strip(),
                                "first_line": text.strip().splitlines()[0][:160] if text.strip() else ""},
                               ensure_ascii=False) + "\n")


def post_text(text: str, target: str | None = None, paper_lines_allowed_by: str = "", asked_by: str = "") -> dict:
    """Post to the lab channel (or a named target). Lines about the paper are left out of the lab channel unless
    the operator allowed this one post (paper_lines_allowed_by: who allowed it and why; recorded in
    state/slack_paper_exceptions.jsonl). Operator, 2026-12-02: the post announcing how members can keep their
    papers was to go to the lab channel, and every line of it named papers. Where the lab channel takes posts
    only on request (lab_channel_waits), asked_by says who asked."""
    site = _site()
    if target:
        t = (site.get("targets") or {}).get(target) or {}
        if t.get("slack_bot_token") and t.get("slack_channel"):     # a bot token also lets replies be read back
            r = _api("chat.postMessage", t["slack_bot_token"], {"channel": t["slack_channel"], "text": text[:39000]})
            return {"posted": bool(r.get("ok")), "target": target, "ts": r.get("ts"), "error": r.get("error")}
        url = t.get("slack_webhook_url")
        if not url:
            return {"posted": False, "reason": f"no webhook for target {target!r}: python3 hub/slackpost.py set-webhook --target {target}"}
        req = urllib.request.Request(url, data=json.dumps({"text": text[:39000]}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return {"posted": resp.status == 200, "target": target}
    if site.get("paused"):
        return {"posted": False, "reason": f"lab channel paused since {site['paused'].get('since')}: "
                                           f"{site['paused'].get('note', '')} (python3 hub/slackpost.py resume)"}
    waits = lab_channel_waits(site, asked_by)
    if waits:
        return waits
    _note_asked(site, asked_by, text)
    if paper_lines_allowed_by.strip():
        left_out, note = 0, {"paper_lines_allowed_by": paper_lines_allowed_by.strip()}
        with (ROOT / "state" / "slack_paper_exceptions.jsonl").open("a") as f:
            f.write(json.dumps({"unix_s": round(time.time()), "allowed_by": paper_lines_allowed_by.strip(),
                                "first_line": text.strip().splitlines()[0][:160] if text.strip() else ""},
                               ensure_ascii=False) + "\n")
    else:
        text, left_out = without_paper(text)
        note = {"left_out_lines_about_the_paper": left_out} if left_out else {}
    if not text.strip():
        return {"posted": False, "reason": "nothing to post: every line was about the paper", **note}
    token, channel = site.get("slack_bot_token"), site.get("slack_channel")
    if token and channel:
        r = _api("chat.postMessage", token, {"channel": channel, "text": text[:39000]})
        return {"posted": bool(r.get("ok")), "error": r.get("error"), **note}
    url = site.get("slack_webhook_url")
    if url:
        req = urllib.request.Request(url, data=json.dumps({"text": text[:39000]}).encode(),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            return {"posted": resp.status == 200, **note}
    return {"posted": False, "reason": "no slack_bot_token/slack_channel or slack_webhook_url in site/registry/site.json"}


def ask(text: str, target: str = "onsite") -> dict:
    """Post a request for a person and remember it, so its replies and reactions can be read back."""
    import time
    out = post_text(text, target)
    if out.get("ts"):
        ASKS.parent.mkdir(parents=True, exist_ok=True)
        with ASKS.open("a") as fh:
            fh.write(json.dumps({"target": target, "ts": out["ts"], "text": text, "unix_s": time.time()}) + "\n")
    return out


def answers(target: str, ts: str) -> dict:
    """Reactions on a posted request and the replies in its thread (needs the target's bot token)."""
    t = (_site().get("targets") or {}).get(target) or {}
    token, channel = t.get("slack_bot_token"), t.get("slack_channel")
    if not (token and channel):
        return {"read": False, "reason": f"no bot token for target {target!r}: python3 hub/slackpost.py set-token --target {target} --channel <ID>"}
    got = _api("reactions.get", token, {"channel": channel, "timestamp": ts, "full": "true"})
    reactions = [{"name": r.get("name"), "count": r.get("count")} for r in (got.get("message") or {}).get("reactions") or []]
    thread = _api("conversations.replies", token, {"channel": channel, "ts": ts, "limit": 50})
    replies = [{"user": m.get("user"), "text": m.get("text"), "ts": m.get("ts")}
               for m in (thread.get("messages") or [])[1:]]
    # people often answer in the channel instead of the thread: their messages after the request count too
    later = _api("conversations.history", token, {"channel": channel, "oldest": ts, "limit": 15})
    after = [{"user": m.get("user"), "text": m.get("text"), "ts": m.get("ts")}
             for m in later.get("messages") or [] if m.get("user") and not m.get("subtype") and not m.get("bot_id")]
    return {"read": bool(got.get("ok") and thread.get("ok") and later.get("ok")), "reactions": reactions,
            "replies": replies, "after": after, "error": got.get("error") or thread.get("error") or later.get("error")}


def open_asks(target: str = "onsite") -> list[dict]:
    """Every remembered request of this target with what people answered so far."""
    try:
        rows = [json.loads(line) for line in ASKS.read_text().splitlines() if line.strip()]
    except OSError:
        return []
    return [{**row, **answers(target, row["ts"])} for row in rows if row.get("target") == target]


def _marks(rows: list[dict]) -> set:
    out = set()
    for row in rows:
        out |= {(row["ts"], "reaction", r["name"], r["count"]) for r in row.get("reactions") or []}
        out |= {(row["ts"], "reply", m["ts"]) for m in (row.get("replies") or []) + (row.get("after") or [])}
    return out


def wait_answer(target: str = "onsite", every_s: float = 120, max_s: float = 24 * 3600) -> list[dict]:
    """Block until someone reacts or replies to a remembered request after this call started; return the requests
    with what is new. Slack lets apps outside its directory read history about once a minute, hence every_s."""
    import time
    seen = _marks(open_asks(target))
    end = time.time() + max_s
    while time.time() < end:
        time.sleep(every_s)
        rows = open_asks(target)
        new = _marks(rows) - seen
        if new:
            stamps = {m[0] for m in new}
            return [row for row in rows if row["ts"] in stamps]
    return []


def _move_default(to_paused: bool, note: str = "") -> dict:
    """Pause or resume the lab channel by moving its webhook/token in the secret file (never printed)."""
    import os
    import time
    try:
        current = json.loads(SECRET.read_text())
    except (OSError, json.JSONDecodeError):
        current = {}
    keys = ("slack_webhook_url", "slack_bot_token")
    if to_paused:
        if current.get("paused"):
            return {"paused": True, "already": True, "since": current["paused"].get("since")}
        aside = {k: current.pop(k) for k in keys if current.get(k)}
        current["paused"] = {"since": time.strftime("%Y-%m-%d %H:%M"), "note": note, "aside": aside}
    else:
        if not current.get("paused"):
            return {"paused": False, "already": True}
        current.update(current.pop("paused").get("aside") or {})
    SECRET.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(SECRET, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(current, fh, indent=1)
    return {"paused": to_paused, "since": (current.get("paused") or {}).get("since")}


def post_images(text: str, images: list[str | Path], channel: str | None = None, asked_by: str = "",
                thread_ts: str | None = None) -> dict:
    """A message with pictures (Slack's external upload: get URL, upload, complete), in the lab channel or, with
    `channel`, in that channel of the same workspace (operator, 2026-12-06: task videos have their own channels).
    What was meant for a named channel never falls back to words alone in the lab channel."""
    site = _site()
    if site.get("paused"):
        return {**post_text(text), "images": 0}
    if not channel:                                    # the lab channel: only when the operator asked
        waits = lab_channel_waits(site, asked_by)
        if waits:
            return {**waits, "images": 0}
    text, left_out = without_paper(text)
    if not text.strip():                               # a success about the paper: neither its words nor its pictures
        return {"posted": False, "reason": "nothing to post: every line was about the paper", "images": 0,
                "left_out_lines_about_the_paper": left_out}
    named = bool(channel)
    token, channel = site.get("slack_bot_token"), channel or site.get("slack_channel")
    if not (token and channel):
        if named:
            return {"posted": False, "images": 0, "channel": channel, "reason": "the hub has no slack_bot_token"}
        out = post_text(text + "\n(pictures not attached: the hub has no slack_bot_token)", asked_by=asked_by)
        return {**out, "images": 0}
    files, refused = [], None
    for image in images[:10]:
        path = Path(image)
        if not path.is_file():
            continue
        data = path.read_bytes()
        got = _api("files.getUploadURLExternal", token, {"filename": path.name, "length": len(data)})
        if not got.get("ok"):
            refused = got.get("error")
            continue
        req = urllib.request.Request(got["upload_url"], data=data, method="POST")
        with urllib.request.urlopen(req, timeout=120):
            pass
        files.append({"id": got["file_id"], "title": path.name})
    if not files:
        if named:
            return {"posted": False, "images": 0, "channel": channel, "error": refused or "no file to upload"}
        return {**post_text(text, asked_by=asked_by), "images": 0}
    if not named:
        _note_asked(site, asked_by, text)
    r = _api("files.completeUploadExternal", token,
             json.dumps({"files": files, "channel_id": channel, "initial_comment": text[:3900],
                         **({"thread_ts": thread_ts} if thread_ts else {})}).encode(),   # a reply in a thread, with its pictures (operator 2026-12-07: usable pictures go with the words)
             content_type="application/json; charset=utf-8")
    shared = ((r.get("files") or [{}])[0].get("shares") or {})
    ts = next((share[0].get("ts") for kind in ("public", "private")
               for share in (shared.get(kind) or {}).values() if share), None)
    return {"posted": bool(r.get("ok")), "images": len(files), "error": r.get("error"),
            "file_ids": [f["id"] for f in files], "channel": channel, "ts": ts}


def ts_of_file(channel: str, file_id: str | None, tries: int = 6, wait_s: float = 2.0, api=None, token=None) -> str | None:
    """The time stamp of the hub's own post that carries this uploaded file, read from the channel's newest
    messages. files.completeUploadExternal says ok before the file is shared, so its answer has no `shares`
    and post_images returned ts None: every clip meant for the thread under a video was skipped, silently,
    from 2026-12-15 until the operator said so on 12-16."""
    api, token = api or _api, token or _site().get("slack_bot_token")
    if not (token and channel and file_id):
        return None
    for i in range(tries):
        got = api("conversations.history", token, {"channel": channel, "limit": 20})
        for m in got.get("messages") or []:
            if any(f.get("id") == file_id for f in m.get("files") or []):
                return m.get("ts")
        if i + 1 < tries:
            time.sleep(wait_s)
    return None


def reply(channel: str, thread_ts: str, text: str) -> dict:
    """Answer in the thread a person wrote in (hub/slackinbox.py finds what they wrote). Keep it to what that
    thread's post is about (operator, 2026-12-07)."""
    token = _site().get("slack_bot_token")
    if not token:
        return {"posted": False, "reason": "no slack_bot_token in site/registry/site.json"}
    r = _api("chat.postMessage", token, {"channel": channel, "thread_ts": thread_ts, "text": text[:39000]})
    return {"posted": bool(r.get("ok")), "ts": r.get("ts"), "error": r.get("error")}


def delete(file_ids: list[str] = (), ts: str | None = None, channel: str | None = None) -> dict:
    """Take back what the hub posted: its uploaded files (file_ids, as post_images returned them) and/or one message
    (ts) in `channel` (the lab channel if not given; a video's post is in its video channel, and taking back its
    file leaves the announcement standing: 2026-12-08). Only the hub's own posts; the bot can read nothing in the
    channel, so the ids come from the post's record (2026-12-03: two videos posted by mistake could not be found
    again without them)."""
    site = _site()
    token, channel = site.get("slack_bot_token"), channel or site.get("slack_channel")
    if not token:
        return {"deleted": False, "error": "the hub has no slack_bot_token"}
    out = {"files": {}, "message": None}
    for fid in file_ids:
        r = _api("files.delete", token, {"file": fid})
        out["files"][fid] = r.get("ok") or r.get("error")
    if ts:
        r = _api("chat.delete", token, {"channel": channel, "ts": ts})
        out["message"] = r.get("ok") or r.get("error")
    return out


def edit(ts: str, text: str, channel: str | None = None) -> dict:
    """Correct the words of one of the hub's own messages (ts) in `channel` (the lab channel if not given), in place:
    a wrong fact in a thread reply is fixed where it was read (2026-12-08: a tube's size)."""
    site = _site()
    token, channel = site.get("slack_bot_token"), channel or site.get("slack_channel")
    if not token:
        return {"edited": False, "error": "the hub has no slack_bot_token"}
    text, _ = without_paper(text)
    r = _api("chat.update", token, {"channel": channel, "ts": ts, "text": text})
    return {"edited": bool(r.get("ok")), "error": None if r.get("ok") else r.get("error")}


QUEUE = ROOT / "state" / "slack_queue"


def _holds_secret() -> bool:
    """Whether this process may read the channel's key. state/secrets is the operator's alone (2026-12-01:
    members could read and rewrite the webhook); a member's process asks the operator's side to post."""
    return os.access(SECRET, os.R_OK) or not SECRET.exists() and os.access(SECRET.parent.parent, os.W_OK) \
        and os.getuid() == ROOT.stat().st_uid


def success(member: str, task: str, summary: str, images: list[str | Path]) -> dict:
    """A success the person confirmed, with its pictures, in the lab's channel. From a member's own account
    the post is left in state/slack_queue/ and sent by the operator's side within half a minute (flush_queue)."""
    text = f"*{task}* — {member}\n{summary.strip()}"
    if not _holds_secret():
        QUEUE.mkdir(parents=True, exist_ok=True)
        entry = QUEUE / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}.json"
        tmp = entry.with_suffix(".tmp")
        tmp.write_text(json.dumps({"text": text, "images": [str(p) for p in images], "member": member,
                                   "unix_s": round(time.time())}, ensure_ascii=False))
        os.chmod(tmp, 0o664)
        tmp.replace(entry)
        return {"posted": False, "queued": True, "note": "the lab's channel is posted to by the bench's own account; "
                                                         "this goes out within half a minute"}
    try:
        return post_images(text, images)
    except Exception as exc:                            # noqa: BLE001 - Slack is a courtesy, never a failure
        return {"posted": False, "reason": str(exc)[:200]}


def flush_queue() -> list[dict]:
    """The operator's side: send what members' processes left in the queue (hub/promote.py --watch calls this)."""
    out = []
    for entry in sorted(QUEUE.glob("*.json")) if QUEUE.is_dir() else []:
        try:
            rec = json.loads(entry.read_text())
            images = [p for p in rec.get("images", []) if os.access(p, os.R_OK)]
            result = post_images(rec["text"], images)
        except Exception as exc:                        # noqa: BLE001
            result = {"posted": False, "reason": str(exc)[:200]}
        entry.unlink(missing_ok=True)
        out.append({"queued_by": rec.get("member") if isinstance(rec, dict) else None, **result})
    return out


def main() -> int:
    import argparse
    import getpass
    parser = argparse.ArgumentParser(description="Slack for the hub: store the secret, or send a test line.")
    parser.add_argument("action", choices=["set-webhook", "set-token", "test", "status", "say", "ask", "answers", "wait",
                                           "pause", "resume"])
    parser.add_argument("text", nargs="?", help="with say: the message")
    parser.add_argument("--channel", default=None,
                        help="with set-token: the channel ID (default: slack_channel in site/registry/site.json)")
    parser.add_argument("--from-file", type=Path, help="with set-token: read the token from this file (one line) and "
                                                      "delete the file, so it is never typed or shown")
    parser.add_argument("--target", help="a named channel with its own webhook (e.g. onsite)")
    parser.add_argument("--paper-lines-allowed-by", default="",
                        help="with say: keep lines about papers in this one post to the lab channel; say who allowed it "
                             "and why (only on the operator's word; recorded)")
    parser.add_argument("--asked-by", default="",
                        help="with say, where the lab channel takes posts only on request: who asked for this post "
                             "and their words (recorded)")
    args = parser.parse_intermixed_args()        # say --target onsite "text" and say "text" --target onsite
    if args.action == "set-webhook":
        _store(args.target, slack_webhook_url=getpass.getpass("incoming webhook URL (not shown): ").strip())
        print("stored in state/secrets/slack.json (mode 600)" + (f" as target {args.target}" if args.target else ""))
    elif args.action == "say":
        print(json.dumps(post_text(args.text or "", args.target, args.paper_lines_allowed_by, args.asked_by)))
    elif args.action == "set-token":
        if args.from_file:
            token = args.from_file.read_text().strip()
            args.from_file.unlink()
        else:
            token = getpass.getpass("bot token xoxb-... (not shown): ").strip()
        if not token.startswith("xoxb-"):
            print("that is not a bot token (it starts with xoxb-); nothing stored")
            return 1
        channel = args.channel or _site().get("slack_channel")
        if not channel:
            raise SystemExit("say which channel: --channel <channel ID> (none is set in site/registry/site.json)")
        _store(args.target, slack_bot_token=token, slack_channel=channel)
        print("stored in state/secrets/slack.json (mode 600)" + (f" as target {args.target}" if args.target else ""))
    elif args.action == "ask":
        print(json.dumps(ask(args.text or "", args.target or "onsite")))
    elif args.action == "answers":
        print(json.dumps(open_asks(args.target or "onsite"), ensure_ascii=False, indent=1))
    elif args.action == "wait":
        print(json.dumps(wait_answer(args.target or "onsite"), ensure_ascii=False, indent=1))
    elif args.action == "pause":
        print(json.dumps(_move_default(True, args.text or "")))
    elif args.action == "resume":
        print(json.dumps(_move_default(False)))
    elif args.action == "test":
        print(json.dumps(post_text(f"WetRobo hub: Slack posting is set up (test line from {_site().get('name') or 'this bench'}).", args.target)))
    else:
        site = _site()
        print(json.dumps({"paused": {k: v for k, v in (site.get("paused") or {}).items() if k != "aside"} or False,
                          "bot_token": bool(site.get("slack_bot_token")), "channel": site.get("slack_channel"),
                          "webhook": bool(site.get("slack_webhook_url")),
                          "targets": {k: sorted(n for n, v in t.items() if v) for k, t in (site.get("targets") or {}).items()}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
