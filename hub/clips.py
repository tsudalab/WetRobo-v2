"""Video of what just happened on the bench, kept when something goes wrong — with a label.

The cameras' brokers (camd) keep only the newest frame, so when a bottle tipped over
during an alignment (2026-10-22) all that existed were stills from before and after.
member_n is building a VLM that detects errors; it needs the moments themselves and
what each one was. So:

  * `--watch` (the supervisor runs it) keeps the last BUFFER_S of every live camera
    (SAMPLE_HZ per camera, from state/frames) and of each arm's state (state/arm*.json)
    in memory.
  * When an event arrives it writes a clip: one mp4 per camera, each frame's time, the
    arm states, a few stills, and `label.json`. Events are
      - a new line in state/outcomes.jsonl (report_outcome; success clips are kept too —
        a detector needs the normal case), whole buffer, the moment unknown;
      - stop_arm, and mark_event (an agent or a person: "it just fell"), the minute
        before and PRE/POST around the call — these carry the moment.
  * Every clip is a line in state/clips/index.jsonl: the manifest to load as a dataset.

    state/clips/<id>/label.json            kind, event_unix_s, task, summary, by, source
    state/clips/<id>/<camera>.mp4          + <camera>.frames.json (unix_s of each frame)
    state/clips/<id>/<camera>-event.jpg    the frame nearest the moment
    state/clips/<id>/arms.jsonl            q_rad, gripper, torque, ee_xyz per sample

    python3 hub/clips.py --watch
    python3 hub/clips.py --mark toppled --note "bottle fell during alignment"   # now
    python3 hub/clips.py --list
    python3 hub/clips.py --label <id> --kind toppled --at 1792629012.5 --by member_n
    python3 hub/clips.py --import-outcomes     # past outcomes: their stills + a label

`kind` from text is a keyword guess (`kind_by: "keywords"`); a person's --label
replaces it (`kind_by: <who>`). Clips travel to the lab server with the rest of
state/ (hub/shipper.py); locally the oldest videos go once the server holds them and
the folder is over BUDGET_BYTES.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import subprocess
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))
from hub import videotools  # noqa: E402
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

STATE = ROOT / "state"
FRAMES = STATE / "frames"
CLIPS = STATE / "clips"
REQUESTS = CLIPS / "requests"
INDEX = CLIPS / "index.jsonl"
OUTCOMES = STATE / "outcomes.jsonl"
BUFFER_S = 480.0
SAMPLE_HZ = 3.0
PRE_S, POST_S = 60.0, 10.0
BUDGET_BYTES = 6 << 30

KINDS = ["toppled", "dropped", "missed_grasp", "collision", "slipped", "stalled", "wrong_target",
         "other_error", "success"]
KEYWORDS = [("toppled", r"toppl|tipp|tip over|fell over|knocked over|side-lying|on its side|倒れ|倒し"),
            ("dropped", r"\bdropp|fell out|fell from|落と|落ち"),
            ("slipped", r"slipp|slid out|滑"),
            ("missed_grasp", r"miss|empty grasp|not grasp|no grasp|outside (the )?fingers|つかめ|掴め"),
            ("collision", r"collid|collision|\bhit\b|bump|ぶつか|衝突"),
            ("stalled", r"stall|stuck|timed? ?out|止まっ"),
            ("wrong_target", r"wrong (object|target)|違う")]


def guess_kind(text: str, outcome: str = "") -> str:
    if outcome == "success":
        return "success"
    low = (text or "").lower()
    for kind, pattern in KEYWORDS:
        if re.search(pattern, low):
            return kind
    return "other_error"


def _now_id(t: float, kind: str) -> str:
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(t)) + f"-{kind}"


# --- asking for a clip (any process) -------------------------------------------------

def request(kind: str, note: str = "", by: str = "", arm: str = "", source: str = "mark",
            at: float | None = None, task: str = "") -> dict:
    """Ask the recorder for a clip round `at` (default now). Returns what was asked."""
    at = at or time.time()
    req = {"unix_s": at, "kind": kind if kind in KINDS else guess_kind(f"{kind} {note}"),
           "note": note, "by": by, "arm": arm, "source": source, "task": task}
    REQUESTS.mkdir(parents=True, exist_ok=True)
    path = REQUESTS / f"{at:.3f}-{os.getpid()}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(req, ensure_ascii=False))
    tmp.replace(path)
    return {**req, "clip": "the recorder writes it under state/clips/ about "
                           f"{POST_S:.0f} s from now; it is listed in state/clips/index.jsonl"}


# --- the recorder ---------------------------------------------------------------------

class Recorder:
    def __init__(self):
        self.frames: dict[str, collections.deque] = {}
        self.arms: collections.deque = collections.deque()
        self.last_stamp: dict[str, float] = {}
        self.lock = threading.Lock()
        try:
            self.outcome_offset = OUTCOMES.stat().st_size
        except OSError:
            self.outcome_offset = 0

    def sample(self) -> None:
        from hub import registry
        now = time.time()
        for cam in sorted(registry.live_camera_names()):
            try:
                stamp = json.loads((FRAMES / f"{cam}.json").read_text()).get("unix_s", 0)
                if stamp <= self.last_stamp.get(cam, 0):
                    continue
                data = (FRAMES / f"{cam}.jpg").read_bytes()
            except (OSError, ValueError):
                continue
            if not data.startswith(b"\xff\xd8"):
                continue                                # caught mid-write
            self.last_stamp[cam] = stamp
            with self.lock:
                self.frames.setdefault(cam, collections.deque()).append((stamp, data))
        for path in STATE.glob("arm*.json"):
            try:
                d = json.loads(path.read_text())
            except (OSError, ValueError):
                continue
            if "q_rad" in d:
                self.arms.append({k: d.get(k) for k in ("arm", "unix_s", "q_rad", "moving", "torque_Nm",
                                                       "ee_xyz_m", "gripper_ratio", "gripper_state",
                                                       "gripper_effort_Nm")})
        with self.lock:
            for q in self.frames.values():
                while q and now - q[0][0] > BUFFER_S:
                    q.popleft()
            while self.arms and now - (self.arms[0].get("unix_s") or 0) > BUFFER_S:
                self.arms.popleft()

    def new_outcomes(self) -> list[dict]:
        try:
            size = OUTCOMES.stat().st_size
        except OSError:
            return []
        if size < self.outcome_offset:
            self.outcome_offset = 0
        if size == self.outcome_offset:
            return []
        with OUTCOMES.open() as f:
            f.seek(self.outcome_offset)
            text = f.read()
        self.outcome_offset += len(text.encode())
        out = []
        for line in text.splitlines():
            try:
                o = json.loads(line)
            except ValueError:
                continue
            text_all = f"{o.get('summary', '')} {o.get('hindsight', '')}"
            out.append({"unix_s": o.get("unix_s", time.time()), "event_known": False,
                        "kind": guess_kind(text_all, o.get("outcome", "")), "source": "report_outcome",
                        "by": o.get("member", ""), "task": o.get("task", ""), "outcome": o.get("outcome"),
                        "note": o.get("summary", ""), "hindsight": o.get("hindsight", ""),
                        "images": o.get("images", [])})
        return out

    def write(self, ev: dict) -> Path:
        at = float(ev["unix_s"])
        if ev.get("event_known", True):
            lo, hi = at - PRE_S, at + POST_S
        else:
            lo, hi = 0.0, at + 1.0                       # the moment is somewhere in the buffer
        with self.lock:
            frames = {c: [f for f in q if lo <= f[0] <= hi] for c, q in self.frames.items()}
            arms = [a for a in self.arms if lo <= (a.get("unix_s") or 0) <= hi]
        clip_id = _now_id(at, ev["kind"])
        d = CLIPS / clip_id
        n = 1
        while d.exists():
            n += 1
            d = CLIPS / f"{clip_id}-{n}"
        d.mkdir(parents=True)
        cams = {}
        for cam, fs in frames.items():
            if len(fs) < 2:
                continue
            span = fs[-1][0] - fs[0][0]
            fps = max(1.0, (len(fs) - 1) / span) if span > 0 else SAMPLE_HZ
            mp4 = d / f"{cam}.mp4"
            proc = subprocess.run(
                [videotools.ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "image2pipe", "-framerate", f"{fps:.3f}",
                 "-c:v", "mjpeg", "-i", "-", "-c:v", "libx264", "-crf", "26", "-pix_fmt", "yuv420p",
                 "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", str(mp4)],
                input=b"".join(f[1] for f in fs), capture_output=True, timeout=600)
            nearest = min(fs, key=lambda f: abs(f[0] - at))
            (d / f"{cam}-event.jpg").write_bytes(nearest[1])
            (d / f"{cam}-first.jpg").write_bytes(fs[0][1])
            (d / f"{cam}.frames.json").write_text(json.dumps([round(f[0], 3) for f in fs]))
            cams[cam] = {"frames": len(fs), "seconds": round(span, 1), "fps": round(fps, 2),
                         "mp4": mp4.name if proc.returncode == 0 else None,
                         "error": proc.stderr.decode()[-300:] if proc.returncode else None}
        if arms:
            (d / "arms.jsonl").write_text("".join(json.dumps(a) + "\n" for a in arms))
        label = {"id": d.name, "kind": ev["kind"],
                 "kind_by": ev.get("by") if ev.get("source") in ("mark", "label") and ev.get("kind") in KINDS
                 else "keywords",
                 "event_unix_s": at if ev.get("event_known", True) else None,
                 "event_known": ev.get("event_known", True),
                 "window_unix_s": [round(min((f[0] for fs in frames.values() for f in fs), default=at), 3),
                                   round(max((f[0] for fs in frames.values() for f in fs), default=at), 3)],
                 "source": ev.get("source"), "by": ev.get("by", ""), "arm": ev.get("arm", ""),
                 "task": ev.get("task", ""), "outcome": ev.get("outcome"), "note": ev.get("note", ""),
                 "hindsight": ev.get("hindsight", ""), "images": ev.get("images", []),
                 "cameras": cams, "arm_samples": len(arms), "path": str(d.relative_to(ROOT))}
        (d / "label.json").write_text(json.dumps(label, ensure_ascii=False, indent=1))
        with INDEX.open("a") as f:
            f.write(json.dumps(label, ensure_ascii=False) + "\n")
        return d

    def due_requests(self) -> list[dict]:
        out = []
        for path in sorted(REQUESTS.glob("*.json")):
            try:
                req = json.loads(path.read_text())
            except (OSError, ValueError):
                path.unlink(missing_ok=True)
                continue
            if time.time() < req["unix_s"] + POST_S:
                continue                                # wait for the seconds after it
            path.unlink(missing_ok=True)
            out.append({**req, "event_known": True})
        return out


def keep_within_budget() -> list[str]:
    """Delete the oldest clips' videos once the lab server holds them, over BUDGET_BYTES."""
    files = sorted((p for p in CLIPS.glob("*/*.mp4")), key=lambda p: p.stat().st_mtime)
    total = sum(p.stat().st_size for p in CLIPS.rglob("*") if p.is_file())
    if total <= BUDGET_BYTES:
        return []
    try:
        shipped = json.loads((STATE / "shipped_index.json").read_text())
    except (OSError, ValueError):
        return []
    gone = []
    for p in files:
        if total <= BUDGET_BYTES:
            break
        rec = shipped.get(f"hub-state/{p.relative_to(STATE)}")
        size = p.stat().st_size
        if not rec or rec[0] != size:
            continue                                    # not on the server yet: keep it
        p.unlink()
        total -= size
        gone.append(str(p.relative_to(ROOT)))
    return gone


def watch(interval_s: float) -> None:
    rec = Recorder()
    CLIPS.mkdir(parents=True, exist_ok=True)
    pending: list[dict] = []
    last_prune = 0.0
    while True:
        try:
            rec.sample()
            pending += rec.new_outcomes() + rec.due_requests()
            for ev in pending:
                d = rec.write(ev)
                print(json.dumps({"unix_s": round(time.time(), 1), "clip": d.name}), flush=True)
            pending = []
            if time.time() - last_prune > 3600:
                last_prune = time.time()
                gone = keep_within_budget()
                if gone:
                    print(json.dumps({"pruned_videos": gone}), flush=True)
        except Exception as exc:                        # noqa: BLE001 - a recorder must not die
            pending = []
            print(json.dumps({"unix_s": time.time(), "error": str(exc)[:300]}), flush=True)
        time.sleep(interval_s)


# --- reading and labelling --------------------------------------------------------------

def listing() -> list[dict]:
    try:
        return [json.loads(l) for l in INDEX.read_text().splitlines() if l.strip()]
    except (OSError, ValueError):
        return []


def relabel(clip_id: str, kind: str, by: str, at: float | None = None, note: str = "") -> dict:
    """A person's (or reviewer's) label replaces the guess; the index gets the new line."""
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    path = CLIPS / clip_id / "label.json"
    label = json.loads(path.read_text())
    label.setdefault("history", []).append({k: label.get(k) for k in ("kind", "kind_by", "event_unix_s")})
    label.update({"kind": kind, "kind_by": by, "relabelled_unix_s": time.time()})
    if at:
        label.update({"event_unix_s": at, "event_known": True})
    if note:
        label["label_note"] = note
    path.write_text(json.dumps(label, ensure_ascii=False, indent=1))
    with INDEX.open("a") as f:                          # last line per id wins
        f.write(json.dumps(label, ensure_ascii=False) + "\n")
    return label


def import_outcomes() -> int:
    """Past outcomes have no video; keep their stills and label as clips of kind 'stills'."""
    done = {l.get("source_unix_s") for l in listing() if l.get("source") == "outcome_stills"}
    n = 0
    for line in OUTCOMES.read_text().splitlines():
        try:
            o = json.loads(line)
        except ValueError:
            continue
        if o.get("unix_s") in done or not o.get("images"):
            continue
        local = []
        for url in o["images"]:
            hit = re.search(r"/analysis/(.+)$", url)
            if hit and (STATE / "analysis" / hit.group(1)).is_file():
                local.append(f"state/analysis/{hit.group(1)}")
        text_all = f"{o.get('summary', '')} {o.get('hindsight', '')}"
        t = o.get("unix_s", 0)
        label = {"id": _now_id(t, guess_kind(text_all, o.get("outcome", ""))) + "-stills",
                 "kind": guess_kind(text_all, o.get("outcome", "")), "kind_by": "keywords",
                 "event_unix_s": None, "event_known": False, "source": "outcome_stills",
                 "source_unix_s": t, "by": o.get("member", ""), "task": o.get("task", ""),
                 "outcome": o.get("outcome"), "note": o.get("summary", ""),
                 "hindsight": o.get("hindsight", ""), "images": o["images"], "stills": local,
                 "cameras": {}, "path": None}
        CLIPS.mkdir(parents=True, exist_ok=True)
        with INDEX.open("a") as f:
            f.write(json.dumps(label, ensure_ascii=False) + "\n")
        n += 1
    return n


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--watch", action="store_true")
    p.add_argument("--interval-s", type=float, default=1.0 / SAMPLE_HZ)
    p.add_argument("--mark", metavar="KIND", help=f"ask for a clip round now: {', '.join(KINDS)}")
    p.add_argument("--note", default="")
    p.add_argument("--by", default=os.environ.get("USER", ""))
    p.add_argument("--arm", default="")
    p.add_argument("--list", action="store_true")
    p.add_argument("--label", metavar="CLIP_ID")
    p.add_argument("--kind")
    p.add_argument("--at", type=float)
    p.add_argument("--import-outcomes", action="store_true")
    a = p.parse_args()
    if a.watch:
        watch(a.interval_s)
    elif a.mark:
        print(json.dumps(request(a.mark, a.note, a.by, a.arm, at=a.at), ensure_ascii=False, indent=1))
    elif a.label:
        print(json.dumps(relabel(a.label, a.kind, a.by, a.at, a.note), ensure_ascii=False, indent=1))
    elif a.import_outcomes:
        print(f"{import_outcomes()} outcomes added to {INDEX.relative_to(ROOT)}")
    else:
        latest = {}
        for l in listing():
            latest[l["id"]] = l
        for l in latest.values():
            cams = ",".join(c for c, v in l.get("cameras", {}).items() if v.get("mp4")) or "stills"
            print(f"{l['id']:40s} {l['kind']:13s} {l.get('kind_by') or '':10s} {cams:22s} {l.get('note', '')[:70]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
