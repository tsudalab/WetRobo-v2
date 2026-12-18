"""What has fallen, been dropped or knocked over on the bench: listed on the monitor until it is put back.

Operator, 2026-12-07: "the monitor shows not only cameras and such, but also things that have fallen". The problem
screen (admin/site/problem_screen.py) listed only the machines' own trouble; a cap dropped on the right table on
2026-12-06 lay at its back for a day, known only from one agent's report.

How something gets on the list:
- the hand, on its own: a grip() that stops on something records what the arm now holds (motion.Arm.grip ->
  note_grip). hub/armd.py reads each arm every 2 s; when the jaws then close to empty without having opened,
  what was held slipped out, and the drop is listed with where the hand was.
- an agent: report_fallen (MCP) for what it dropped, knocked over or found lying out of place;
- a person:
    python3 hub/fallen.py add "cap of the 50 mL tube" --where "back of the right table" --table right --by <name>

It stays listed until it is cleared: clear_fallen (MCP) by the agent that put it back, or
    python3 hub/fallen.py                         # what is listed now
    python3 hub/fallen.py clear <id> --by <name>
Nothing here moves or refuses anything. State: state/fallen/open.json (the list), log.jsonl (every add and clear),
held/<arm>.json (what each arm holds now).
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
STATE = ROOT / "state" / "fallen"
OPEN = STATE / "open.json"
LOG = STATE / "log.jsonl"
HELD = STATE / "held"
CLOSED_ON_SOMETHING = 0.03      # a grip that stopped this far above the empty-closed ratio holds something
OPENED_BY = 0.05                # jaws this much wider than when they closed on it: the hand let go on purpose
EMPTY_MARGIN = 0.01             # within this of the empty-closed ratio: nothing between the jaws


def _stamp(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(t))


@contextlib.contextmanager
def _locked():
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / ".lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _load() -> dict:
    try:
        return json.loads(OPEN.read_text())
    except (OSError, ValueError):
        return {}


def _log(rec: dict) -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def items(table: str | None = None) -> list[dict]:
    """What is listed now, oldest first; with a table, only what lies on it (or was not given a table)."""
    rows = sorted(_load().values(), key=lambda r: r.get("since_s", 0))
    return [r for r in rows if table is None or r.get("table") in (table, "", None)]


def rack_only_shifted(what: str, where: str = "", note: str = "") -> bool:
    """A rack that moved, turned or tilted but did not fall: not a thing to put back, and not listed (operator,
    2026-12-15: 「ラックがずれるのは載せない」 - four such reports had stood on the problem screen for days)."""
    import re
    said = (what or "").lower()
    i = said.find("rack")
    if i < 0:
        return False
    # The rack itself: not a tube or cap displaced from a rack ("microtube displaced from the green rack", 12-11).
    # "tube rack" and "microtube rack" are the rack's own name.
    before = re.sub(r"\b(micro)?tubes?\s*$", "", said[:i].rstrip())
    if re.search(r"\b(tubes?|microtubes?|caps?|lids?|flasks?|bottles?|pipettes?|tips?|dish|dishes)\b", before) \
            or re.search(r"\b(from|out of|off|beside|behind|near)\b", before):
        return False
    fell = re.search(r"\b(fell|fallen|knocked over|tipped over|toppled|upside down|on its side|dropped|overturned)\b",
                     said)                               # not the note: "no tube has fallen out" is no fall
    moved = re.search(r"\b(shift|shifted|displaced|moved|turned|rotated|tilted|pushed|slid|nudged)\b", said)
    return bool(moved) and not fell


def add(what: str, where: str = "", table: str = "", by: str = "", source: str = "person", image: str = "",
        arm: str = "", note: str = "", person_clears: bool = False) -> dict:
    """person_clears: the reporter looked at the pictures and saw it lying there, so only a person takes it off the
    list. On 2026-12-18 a pipette knocked off its stand, plainly lying on the table, was answered NO by the eye and
    cleared within the hour, twice."""
    what = (what or "").strip()
    if not what:
        raise ValueError("say what has fallen: e.g. 'cap of the 50 mL tube'")
    t = time.time()
    # Operator, 2026-12-15: 「持っていた物を落としたかどうかでなく、もう取れなくて人手がいないとどうしようもない時だけ教えて」 -
    # the list is what needs a person. A drop seen by the hand (the jaws closing to empty) says nothing about that:
    # the thing usually lies on the table within reach. It is noted in the log, not listed.
    why_not = ("a rack that only shifted or turned is not listed (operator, 2026-12-15)"
               if rack_only_shifted(what, where, note) else
               "a drop seen by the hand is noted, not listed: listed only when a person is needed (operator, 2026-12-15)"
               if source == "hand" else None)
    if why_not:
        rec = {"id": None, "what": what, "where": (where or "").strip(), "table": (table or "").strip(),
               "since_s": round(t), "since": _stamp(t), "by": by or "", "source": source, "listed": False,
               "why": why_not, **({"arm": arm} if arm else {})}
        with _locked():
            _log({"event": "noted", **rec})
        return rec
    with _locked():
        listed = _load()
        n = 1
        while f"{time.strftime('%m%d-%H%M', time.localtime(t))}-{n}" in listed:
            n += 1
        item_id = f"{time.strftime('%m%d-%H%M', time.localtime(t))}-{n}"
        rec = {"id": item_id, "what": what, "where": (where or "").strip(), "table": (table or "").strip(),
               "since_s": round(t), "since": _stamp(t), "by": by or "", "source": source}
        rec.update({k: v for k, v in (("image", image), ("arm", arm), ("note", note), ("person_clears", person_clears)) if v})
        listed[item_id] = rec
        _write(OPEN, listed)
        _log({"event": "added", **rec})
    return rec


def clear(item_id: str, by: str, how: str = "put back") -> dict:
    """It is back (or was never there): off the list. The log keeps it."""
    if not by:
        raise ValueError("say who clears it (--by)")
    with _locked():
        listed = _load()
        if item_id not in listed:
            raise KeyError(f"{item_id} is not listed; listed now: {sorted(listed) or 'nothing'}")
        rec = listed.pop(item_id)
        _write(OPEN, listed)
        _log({"event": "cleared", "id": item_id, "by": by, "how": how, "unix_s": round(time.time()),
              "what": rec.get("what")})
    return rec


# ---- looking again ----------------------------------------------------------------------------------------
# Operator, 2026-12-15: "the problems now list a great many, but I think it is 0 now: make it update properly".
# 54 things had been listed since 12-07, put back long ago and never cleared. So the list is looked at again:
# every RECHECK_EVERY_S the lab's eye (site.json local_model, without thinking) sees the table's measuring cameras
# now and is asked, for each thing listed there, whether it still lies where it was reported. An item it says is
# not there in two looks at least RECHECK_GAP_S apart is cleared, by "auto-check", with what it said in the log.
RECHECK_EVERY_S = 900.0
RECHECK_GAP_S = 600.0
RECHECK_NEW_S = 600.0             # a report younger than this is left alone: someone may be fetching it
RECHECK_BATCH = 6                 # things asked about in one question
FRAME_FRESH_S = 120.0


OUT_OF_VIEW = (r"\b(floor|no camera|not visible|out of (every |the |any )?(camera|view|sight)|unlocated|not found|"
               r"gone from|disappeared|off the (table|bench|edge)|under the (table|bench)|behind the (table|bench))")


def out_of_view(rec: dict) -> bool:
    """The report itself says no camera shows the place (the floor, off the table, unlocated). The eye cannot look
    there, and "I do not see it" is then no reason to clear: on 2026-12-15 the first rechecks cleared "most likely
    on the floor beside arm1's base (no camera shows it)" and "unlocated after edge recovery". Since that day the
    list is what needs a person, which is mostly such things: a person clears them."""
    import re
    text = " ".join(str(rec.get(k) or "") for k in ("what", "where", "note")).lower()
    return re.search(OUT_OF_VIEW, text) is not None


def table_pictures(table: str) -> list[tuple[str, bytes]]:
    """(camera, JPEG) of the table's measuring cameras now: those with a calibration record (fixed and pointed at
    the bench; a wrist camera turns with its arm). A table not given: every such camera."""
    from hub import registry
    frames, calib = ROOT / "state" / "frames", ROOT / "site" / "registry" / "calibration"
    names = registry.cameras_seeing([table]) if table else sorted(
        c.get("name") for c in registry.devices().get("cameras", {}).values() if c.get("name"))
    out = []
    for name in names:
        if not (calib / f"{name}.json").is_file():
            continue
        for path in (frames / f"{name}.analysis.jpg", frames / f"{name}.jpg"):
            if path.is_file() and time.time() - path.stat().st_mtime < FRAME_FRESH_S:
                out.append((name, path.read_bytes()))
                break
    return out


def eye_ask(question: str, pictures: list[tuple[str, bytes]]) -> tuple[str, str]:
    """(the eye's answer, the model's label): the lab's local model, asked without thinking."""
    import base64
    from hub import localagent
    conf = dict(localagent.settings())
    content = [{"type": "text", "text": question}]
    for name, jpeg in pictures:
        content += [{"type": "text", "text": f"camera {name}:"},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()}}]
    # Posted here, not through localagent.chat: that always sends a tool list, and vLLM refuses an empty one
    # (HTTP 400 "`tools` must not be an empty array"; every recheck failed so on 2026-12-15).
    body = {"model": conf["model"], "messages": [{"role": "user", "content": content}], "temperature": 0.0,
            "max_tokens": 300, **(conf.get("plain_request") or {})}
    out = localagent._post(conf, body, 120.0)
    return (out["choices"][0]["message"].get("content") or "").strip(), conf.get("label") or conf.get("model") or "eye"


def _question(table: str, rows: list[dict]) -> str:
    listed = "\n".join(f"{i}. {r.get('what')}" + (f" - {r.get('where')}" if r.get("where") else "")
                       for i, r in enumerate(rows, 1))
    return (f"These pictures show the {table or 'lab'} table of a robot bench, taken just now. Earlier these were "
            f"reported fallen, dropped, knocked over or out of place:\n{listed}\n\nFor each, is it still lying there "
            "now? Answer one line per number and nothing else: '<number>: YES' if you can see it there, "
            "'<number>: NO' if that place is clearly in view and it is not there (it was put back), "
            "'<number>: UNSURE' if the pictures do not show that place well enough to tell.")


def recheck(now: float | None = None, ask=None, pictures=None) -> dict:
    """Look again at everything listed; clear what the eye twice did not see. Returns what it asked and did."""
    import re
    now = time.time() if now is None else now
    ask, pictures = ask or eye_ask, pictures or table_pictures
    by_table: dict[str, list[dict]] = {}
    for rec in items():
        if now - rec.get("since_s", now) >= RECHECK_NEW_S and not out_of_view(rec) and not rec.get("person_clears"):
            by_table.setdefault(rec.get("table") or "", []).append(rec)
    said: dict[str, str] = {}
    model, asked = "", 0
    for table, rows in by_table.items():
        shots = pictures(table)
        if not shots:
            continue
        for start in range(0, len(rows), RECHECK_BATCH):
            batch = rows[start:start + RECHECK_BATCH]
            answer, model = ask(_question(table, batch), shots)
            asked += 1
            for number, word in re.findall(r"(\d+)\s*[:.)\-]\s*(YES|NO|UNSURE)", answer.upper()):
                if 1 <= int(number) <= len(batch):
                    said[batch[int(number) - 1]["id"]] = word
    cleared = []
    with _locked():
        listed = _load()
        for item_id, word in said.items():
            rec = listed.get(item_id)
            if rec is None:
                continue
            checks = (rec.get("checks") or []) + [{"t": round(now), "said": word}]
            rec["checks"] = checks[-10:]
            # Not seen in every look over at least RECHECK_GAP_S. Not "the last two looks that far apart": a monitor
            # restarted for new code looks at once, and on 2026-12-15 four looks in ten minutes (40 of 54 not seen
            # each time) never had two that far apart, so nothing was ever cleared.
            run_start = None
            for c in rec["checks"]:
                run_start = (run_start or c["t"]) if c["said"] == "NO" else None
            if run_start is not None and now - run_start >= RECHECK_GAP_S:
                listed.pop(item_id)
                cleared.append(item_id)
                _log({"event": "cleared", "id": item_id, "by": "auto-check", "unix_s": round(now), "what": rec.get("what"),
                      "how": f"not seen in every look for {round((now - run_start) / 60)} min ({model})"})
            else:
                _log({"event": "checked", "id": item_id, "said": word, "unix_s": round(now), "model": model})
        _write(OPEN, listed)
    return {"asked": asked, "answers": said, "cleared": cleared, "model": model}


# ---- the hand -------------------------------------------------------------------------------------------

def note_grip(arm: str, commanded: float, measured: float, empty: float, expect: str | None = None) -> None:
    """After every grip(): a close that stopped on something is what the arm holds; anything else forgets it."""
    path = HELD / f"{arm}.json"
    if commanded < measured - 0.01 and measured > empty + CLOSED_ON_SOMETHING:
        _write(path, {"arm": arm, "measured": round(float(measured), 4), "expect": expect or "",
                      "since_s": round(time.time(), 1)})
    else:
        with contextlib.suppress(FileNotFoundError):
            path.unlink()


def watch_hand(profile: dict, status: dict) -> dict | None:
    """One look at an arm's status (hub/armd.py, every 2 s): what it held slipped out if the jaws closed to empty
    without having opened. Returns the listed item, or None."""
    arm = profile["name"]
    path = HELD / f"{arm}.json"
    ratio = status.get("gripper_ratio")
    if ratio is None or not path.is_file():
        return None
    try:
        rec = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    empty = float((profile.get("gripper") or {}).get("empty_closed_ratio", 0.0014))
    if ratio > rec["measured"] + OPENED_BY:             # opened on purpose: whatever it held was let go
        with contextlib.suppress(FileNotFoundError):
            path.unlink()
        return None
    if ratio > empty + EMPTY_MARGIN:
        return None
    with contextlib.suppress(FileNotFoundError):
        path.unlink()
    xyz = status.get("ee_xyz_m")
    held_s = time.time() - float(rec.get("since_s") or time.time())
    return add(f"{arm} dropped {rec.get('expect') or 'what it held'}",
               where=f"below or near {arm}'s hand" + (f" (flange at {xyz} m in {arm}'s frame)" if xyz else ""),
               table=profile.get("table") or "", by="hub (gripper)", source="hand", arm=arm,
               note=f"the jaws closed from {rec['measured']:.3f} to {ratio:.3f} without opening, "
                    f"{held_s:.0f} s after the grip")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("add", help="list something that has fallen")
    a.add_argument("what")
    a.add_argument("--where", default="")
    a.add_argument("--table", default="")
    a.add_argument("--image", default="")
    a.add_argument("--by", required=True)
    c = sub.add_parser("clear", help="it is back: take it off the list")
    c.add_argument("id")
    c.add_argument("--by", required=True)
    c.add_argument("--how", default="put back")
    sub.add_parser("recheck", help="look again now: the eye sees each table; what it twice does not see is cleared")
    args = p.parse_args(argv)
    if args.cmd == "recheck":
        print(json.dumps(recheck(), ensure_ascii=False, indent=1))
    elif args.cmd == "add":
        print(json.dumps(add(args.what, args.where, args.table, args.by, image=args.image), ensure_ascii=False,
                         indent=1))
    elif args.cmd == "clear":
        try:
            print(json.dumps(clear(args.id, args.by, args.how), ensure_ascii=False, indent=1))
        except KeyError as exc:
            print(exc.args[0], file=sys.stderr)
            return 1
    else:
        rows = items()
        for r in rows:
            print(f"{r['id']}  {r['since']}  {r.get('table') or '-':6} {r['what']}  ({r.get('where') or ''})")
        if not rows:
            print("nothing listed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
