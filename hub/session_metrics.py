"""What one agent session cost: tokens, time, turns, and how often a person stepped in.

For the transfer experiments (a task built in one lab, reused in another): every number
comes from logs the bench already keeps, nothing is estimated.

    python3 hub/session_metrics.py THREAD_ID_OR_ROLLOUT [--since ISO] [--until ISO] [--csv out.csv]
    python3 hub/session_metrics.py intervene "reset the dropped flask"     # a person stepped in
    python3 hub/session_metrics.py intervene --kind safety_stop "pressed stop"

Codex rollouts (~/.codex/sessions/**/rollout-*<id>.jsonl) give the tokens (the last
token_count's total_token_usage, minus the one before --since when a window is given),
the turns and the tool calls. A user message that starts with the hub's mark
([hub auto] / [hub 自動], hub/codex_say.py) is the hub's automatic nudge; any other
user message after the first is a person typing into the session. Physical help —
resetting a dropped sample, moving the microscope back, a safety stop — leaves no
trace in the rollout, so whoever helps logs it with `intervene` (state/interventions.jsonl).
The imaging PC's done signal (hub/imaging.py) is lab environment, not an intervention.
Arm work in the window comes from state/clips and state/outcomes.jsonl.

A rollout moved off this machine by hub/prune.py comes back with `prune.py --restore`.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SESSIONS = Path.home() / ".codex" / "sessions"
CLIPS = ROOT / "state" / "clips"
OUTCOMES = ROOT / "state" / "outcomes.jsonl"
INTERVENTIONS = ROOT / "state" / "interventions.jsonl"
HUB_MARKS = ("[hub auto]", "[hub 自動]")
# rollout lines worth parsing; world_state and tool outputs are most of the bytes
WANTED = ('"token_count"', '"item_completed"', '"task_started"', '"task_complete"', '"custom_tool_call"',
          '"function_call"', '"session_meta"')


def find_rollout(ref: str) -> Path:
    p = Path(ref).expanduser()
    if p.is_file():
        return p
    hits = sorted(SESSIONS.glob(f"*/*/*/rollout-*{ref}*.jsonl"))
    if not hits:
        raise FileNotFoundError(f"no rollout for {ref} under {SESSIONS}; if it was pruned, "
                                f"python3 hub/prune.py --restore {ref}")
    return hits[-1]


def _ts(s: str) -> float:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()


def _parse_bound(s: str | None) -> float | None:
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        d = dt.datetime.fromisoformat(s)
        return (d if d.tzinfo else d.astimezone()).timestamp()


def _text(item: dict) -> str:
    return " ".join(c.get("text", "") for c in item.get("content", []) if isinstance(c, dict))


def read_rollout(path: Path, since: float | None = None, until: float | None = None) -> dict:
    out = {"rollout": str(path), "thread": None, "cwd": None, "model": None, "first_s": None, "last_s": None,
           "turns": 0, "active_s": 0.0, "tool_calls": 0, "commands": 0, "user_messages": [],
           "tokens": None}
    before, last = None, None
    with path.open(errors="replace") as f:
        for line in f:
            head = line[:240]
            if not any(w in head for w in WANTED):
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            p = d.get("payload") or {}
            t = _ts(d["timestamp"])
            if d.get("type") == "session_meta":
                out["thread"], out["cwd"] = p.get("id"), p.get("cwd")
                continue
            if p.get("type") == "token_count" and p.get("info"):
                if since is not None and t < since:
                    before = p["info"]["total_token_usage"]
                elif until is None or t <= until:
                    last = p["info"]["total_token_usage"]
                continue
            if (since is not None and t < since) or (until is not None and t > until):
                continue
            out["first_s"] = out["first_s"] or t
            out["last_s"] = t
            kind = p.get("type")
            if kind == "task_started":
                out["turns"] += 1
            elif kind == "task_complete" and p.get("started_at") and p.get("completed_at"):
                out["active_s"] += p["completed_at"] - p["started_at"]
            elif kind in ("custom_tool_call", "function_call"):
                out["tool_calls"] += 1
            elif kind == "item_completed":
                item = p.get("item") or {}
                if item.get("type") == "CommandExecution":
                    out["commands"] += 1
                elif item.get("type") == "UserMessage":
                    text = _text(item).strip()
                    out["user_messages"].append({"unix_s": t, "hub": text.startswith(HUB_MARKS), "text": text[:200]})
    if last:
        out["tokens"] = {k: v - (before or {}).get(k, 0) for k, v in last.items()}
    return out


def _clip_time(name: str) -> float | None:
    try:
        return time.mktime(time.strptime(name[:15], "%Y%m%d-%H%M%S"))
    except ValueError:
        return None


def bench(first: float, last: float, member: str | None = None) -> dict:
    """Arm work in the window: recorded clips by label, outcome records."""
    labels: dict[str, int] = {}
    if CLIPS.is_dir():
        for c in CLIPS.iterdir():
            t = _clip_time(c.name)
            if t is not None and first <= t <= last and (not member or _clip_by(c) == member):
                kind = c.name[16:].split("-")[0] or "unknown"
                labels[kind] = labels.get(kind, 0) + 1
    outcomes = []
    if OUTCOMES.is_file():
        for line in OUTCOMES.read_text(errors="replace").splitlines():
            try:
                o = json.loads(line)
            except ValueError:
                continue
            t = o.get("unix_s") or o.get("ts") or o.get("t")
            if isinstance(t, (int, float)) and first <= t <= last and (not member or o.get("member") == member):
                outcomes.append({k: o.get(k) for k in ("task", "outcome", "verified_by")})
    return {"clips": sum(labels.values()), "clip_labels": labels, "outcomes": outcomes}


def _clip_by(clip: Path) -> str:
    try:
        return json.loads((clip / "label.json").read_text()).get("by", "")
    except (OSError, ValueError):
        return ""


def interventions(first: float, last: float) -> list[dict]:
    if not INTERVENTIONS.is_file():
        return []
    out = []
    for line in INTERVENTIONS.read_text().splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if first <= e["unix_s"] <= last:
            out.append(e)
    return out


def intervene(what: str, kind: str = "physical", by: str = "") -> dict:
    entry = {"unix_s": time.time(), "kind": kind, "what": what, "by": by or os.environ.get("USER", "")}
    INTERVENTIONS.parent.mkdir(parents=True, exist_ok=True)
    with INTERVENTIONS.open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def measure(ref: str, since: str | None = None, until: str | None = None, member: str | None = None,
            texts: bool = False) -> dict:
    s, u = _parse_bound(since), _parse_bound(until)
    r = read_rollout(find_rollout(ref), s, u)
    first, last = r["first_s"] or 0, r["last_s"] or 0
    msgs = r.pop("user_messages")
    human = [m for m in msgs[1:] if not m["hub"]]       # the first message is the task prompt
    hub = [m for m in msgs if m["hub"]]
    phys = interventions(first, last)
    r.update(
        wall_s=round(last - first, 1), active_s=round(r["active_s"], 1),
        prompt=(msgs[0]["text"] if msgs else None) if texts else None,
        human_messages=len(human), hub_messages=len(hub),
        logged_interventions=len(phys), interventions=len(human) + len(phys),
        intervention_log=phys, human_message_texts=[m["text"] for m in human] if texts else None,
        **bench(first, last, member))
    return r


ROW = ["thread", "wall_s", "active_s", "turns", "tool_calls", "commands", "human_messages", "hub_messages",
       "logged_interventions", "interventions", "clips", "input_tokens", "cached_input_tokens", "output_tokens",
       "reasoning_output_tokens", "total_tokens"]


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "intervene":
        ap = argparse.ArgumentParser(prog="session_metrics.py intervene")
        ap.add_argument("what")
        ap.add_argument("--kind", default="physical", choices=["physical", "safety_stop", "answer", "other"])
        a = ap.parse_args(sys.argv[2:])
        print(json.dumps(intervene(a.what, a.kind), ensure_ascii=False))
        return 0
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ref", help="Codex thread id (or part of it) or a rollout path")
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--member", help="count only this member's clips and outcomes")
    ap.add_argument("--texts", action="store_true", help="include the prompt and what people typed (may hold private text)")
    ap.add_argument("--csv", help="append one row to this CSV")
    a = ap.parse_args()
    m = measure(a.ref, a.since, a.until, a.member, a.texts)
    print(json.dumps(m, ensure_ascii=False, indent=1))
    if a.csv:
        row = {k: m.get(k) for k in ROW} | {k: (m.get("tokens") or {}).get(k) for k in ROW if "tokens" in k}
        new = not Path(a.csv).exists()
        with open(a.csv, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=ROW)
            if new:
                w.writeheader()
            w.writerow(row)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
