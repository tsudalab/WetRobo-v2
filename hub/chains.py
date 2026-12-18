"""Steps an agent keeps chaining by hand — the API it has not written yet.

A session that runs capture_views → measure_scene → plan_grasp → move_reviewed and
then the same four again has found the shape of one call (#255, the operator's rule).
Agents do not notice this themselves while they work; the operator kept having to say
"make it an API". So the hub watches for it:

  * agent_sessions.py reads every Codex / Claude Code session log incrementally and
    hands each line to `steps_in`, which pulls out the scripts and hub tools the
    agent ran (one key per step: `experiments/bottle_to_front/move_reviewed.py`,
    `mcp:look`, ...). The last steps per session are kept in its cache entry.
  * `chains` finds a run of 2–5 distinct steps the session has repeated 3+ times
    within the last few hours.
  * `attach` hangs the longest such chain on that member's next hub tool result, once
    per chain: what was repeated, how often, how long it took, and the ask — make it
    one call with its checks, then call that.

    python3 hub/chains.py                 # the chains in every recent session
    python3 hub/chains.py --log FILE      # the chains in one session log (any age)
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SEEN_DIR = ROOT / "state" / "chains_seen"
KEEP = 400                      # steps remembered per session
WINDOW_S = 4 * 3600.0           # a chain counts if its repeats fall in this window
MIN_REPEATS = 3
MAX_LEN = 5

SCRIPT_RE = re.compile(r"python[\w.]*\s+(?:-u\s+)?((?:[\w.-]+/)*[\w.-]+\.py)\b")
# Looking, reading and testing are not steps of a procedure.
CONTEXT_FLAGS = {"--config", "--output", "--out", "--hub-root", "--profile", "--site", "--log", "--receipt"}
NOT_A_STEP = re.compile(r"(py_compile|pytest|unittest|quick_validate|setup\.py)")
QUIET_TOOLS = {"arm_status", "read_notes", "robot_facts", "calibration_status", "know", "recall",
               "methods", "acknowledge_directive", "list_arms", "share_insight", "record_method",
               "report_outcome", "request_promotion", "import_method", "submit_work",
               # looking things up and keeping records are not steps of a task to fold into one call: on 2026-12-02 a
               # session that alternated its own script with find_api, then with mark_event, was told twice to fold
               # them (it had already folded the real chain, its script and snapshot_all, after the first nudge)
               "find_api", "mark_event", "report_success", "make_task_video", "renew_arm", "renew_table", "rack_holes", "routes", "look_back_changes",
               "credits", "claim_unit", "release_claim", "workspace_status", "read_notes", "digest"}
TOOL_RE = re.compile(r"mcp__wetrobo__(\w+)")


def _key(script: str) -> str:
    parts = script.split("/")
    return "/".join(parts[-3:])


def _from_command(cmd: str) -> list[tuple[str, str]]:
    """(step key, the command line that ran it) for each script in a shell command."""
    cmd = cmd.replace('\\"', '"').replace("\\n", "\n")
    out = []
    for part in re.split(r"\s*(?:;|&&|\|\||\n)\s*", cmd):
        if NOT_A_STEP.search(part):
            continue
        hit = SCRIPT_RE.search(part)
        if hit:
            line = re.sub(r"\s+\d?>>?\s*\S+|\s+2>&1|\s*\|.*$", "", part[hit.start(1):]).strip()
            # one script with subcommands (transfer.py move / grip / release ...) is several
            # steps, not one retried: the subcommand is part of the step (2026-10-31)
            rest = line[len(hit.group(1)):].split()
            sub = rest[0] if rest and re.fullmatch(r"[a-z][\w-]*", rest[0]) else ""
            # ... or in a request file (--request close01.json): its name, digits stripped
            req = [re.sub(r"\d+$", "", Path(v).stem) for f, v in zip(rest, rest[1:])
                   if f.startswith("--") and f not in CONTEXT_FLAGS and re.search(r"\.(json|ya?ml|toml)$", v)]
            key = _key(hit.group(1)) + (f" {sub}" if sub else (f" {','.join(req)}" if req else ""))
            out.append((key, line[:600]))
    return out


def _ts(value) -> float:
    try:
        return time.mktime(time.strptime(value[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
    except (TypeError, ValueError):
        return 0.0


def steps_in(line: str) -> list[tuple[float, str, str]]:
    """The steps one session-log line records (Codex or Claude Code), with times."""
    if "python" not in line and "mcp__wetrobo__" not in line:
        return []
    try:
        rec = json.loads(line)
    except ValueError:
        return []
    ts = _ts(rec.get("timestamp", ""))
    out: list[tuple[str, str]] = []
    payload = rec.get("payload") or {}
    if payload.get("type") in ("custom_tool_call", "function_call"):           # Codex
        src = payload.get("input") or payload.get("arguments") or ""
        if isinstance(src, dict):
            src = json.dumps(src)
        # tools.exec_command({cmd:"..."}) inside an exec block, or exec_command itself
        for cmd in re.findall(r'cmd"?\s*:\s*"((?:[^"\\]|\\.)*)"', src) + re.findall(r"cmd\s*:\s*`([^`]*)`", src):
            out += _from_command(cmd)
        out += [(f"mcp:{t}", f"{t}({a[:300]})") for t, a in re.findall(r"mcp__wetrobo__(\w+)\(([^)]*)", src)
                if t not in QUIET_TOOLS]
    msg = rec.get("message") or {}
    if rec.get("type") == "assistant" and isinstance(msg.get("content"), list):    # Claude Code
        for c in msg["content"]:
            if c.get("type") != "tool_use":
                continue
            name = c.get("name", "")
            if name == "Bash":
                out += _from_command(str((c.get("input") or {}).get("command", "")))
            elif name.startswith("mcp__wetrobo__") and name[14:] not in QUIET_TOOLS:
                out.append((f"mcp:{name[14:]}", f"{name[14:]}({json.dumps(c.get('input'), ensure_ascii=False)[:300]})"))
    return [(ts, k, c) for k, c in out]


def remember(entry: dict, line: str) -> None:
    """Called by agent_sessions for each new line of a session file."""
    found = steps_in(line)
    if found:
        steps = entry.setdefault("steps", [])
        steps += [[round(t), k, c] for t, k, c in found]
        del steps[:-KEEP]


def chains(steps: list, now: float | None = None, window_s: float = WINDOW_S) -> list[dict]:
    """Runs of 2–MAX_LEN distinct steps repeated MIN_REPEATS+ times, longest first."""
    now = now or time.time()
    seq = []
    for step in steps:
        t, s, cmd = step[0], step[1], (step[2] if len(step) > 2 else "")
        if now - t > window_s or t > now + 1:
            continue
        if seq and seq[-1][1] == s:                     # the same step retried is one step:
            seq[-1] = (seq[-1][0], s, cmd)              # keep the run that went through
            continue
        seq.append((t, s, cmd))
    names = [x[1] for x in seq]
    found = {}
    for n in range(MAX_LEN, 1, -1):
        for i in range(len(names) - n + 1):
            gram = tuple(names[i:i + n])
            if len(set(gram)) < 2:
                continue
            found.setdefault(gram, []).append(i)
    out = []
    for gram, starts in found.items():
        picked, last = [], -10**9                       # non-overlapping occurrences
        for i in starts:
            if i >= last + len(gram):
                picked.append(i)
                last = i
        if len(picked) < MIN_REPEATS:
            continue
        spent = sum(seq[i + len(gram) - 1][0] - seq[i][0] for i in picked)
        out.append({"steps": list(gram), "times": len(picked), "minutes_by_hand": round(spent / 60, 1),
                    "first": time.strftime("%H:%M", time.localtime(seq[picked[0]][0])),
                    "last": time.strftime("%H:%M", time.localtime(seq[picked[-1]][0])),
                    "last_s": seq[picked[-1]][0],
                    # the command lines of each repeat, newest last: what the proposal is made of
                    "runs": [[seq[i + k][2] for k in range(len(gram))] for i in picked[-6:]]})
    # a chain inside a longer one repeated as often says nothing new
    out.sort(key=lambda c: (-len(c["steps"]) * c["times"], -c["times"]))
    kept = []
    for c in out:
        s = " ".join(c["steps"])
        if any(s in " ".join(k["steps"]) and k["times"] >= c["times"] for k in kept):
            continue
        kept.append(c)
    return kept[:5]


def _args(line: str) -> tuple[str, list[str], dict]:
    """script, positional words, {--flag: value} of one command line."""
    import shlex
    try:
        tokens = shlex.split(line)
    except ValueError:
        tokens = line.split()
    script, pos, flags, key = (tokens[0] if tokens else ""), [], {}, None
    for tok in tokens[1:]:
        if tok.startswith("--"):
            key, _, val = tok.partition("=")
            flags[key] = val
            if val:
                key = None
        elif key:
            flags[key] = f"{flags[key]} {tok}".strip()
        else:
            pos.append(tok)
    return script, pos, flags


def _pattern(values: list[str]) -> str:
    """Several values as one: a path that changes only in the middle becomes prefix{…}suffix."""
    uniq = list(dict.fromkeys((v[:40] + "…" if len(v) > 40 else v) or "(none)" for v in values))
    if all("/" in v for v in uniq) and len(uniq) > 1:
        pre = os.path.commonprefix(uniq)
        suf = os.path.commonprefix([v[::-1] for v in uniq])[::-1]
        pre = pre[:pre.rfind("/") + 1] if "/" in pre else pre
        return f"{pre}{{…}}{suf if len(suf) < min(len(v) for v in uniq) - len(pre) else ''}"
    return ", ".join(uniq[:6]) + (" …" if len(uniq) > 6 else "")


def _where(r: dict) -> str:
    if r["kind"] == "promotion":
        return "promotion request " + r["summary"].split("]")[0].strip("[") + ": " + r["path"].split(",")[0]
    return r["path"].split("/work/")[-1]


def existing(c: dict) -> list[str]:
    """What the lab already has for this chain (hub/apis.py), so the agent extends it
    instead of writing a second one: entries that already call every step, then the
    closest by name."""
    try:
        from hub import apis
        entries = apis.build()
        steps = [Path(k.split(" ")[0]).stem for k in c["steps"] if not k.startswith("mcp:")]
        calling = apis.search("", steps, 4, ["script", "skill", "promotion", "hub module"], entries)["results"] \
            if len(steps) >= 2 else []
        near = apis.search(" ".join(steps), None, 6, ["script", "skill", "hub tool", "hub module", "method"],
                           entries)["results"]
    except Exception:                                   # noqa: BLE001 - the proposal stands without it
        return []
    near = [r for r in near if r["name"] not in steps and r["name"] not in {x["name"] for x in calling}][:4]
    out = []
    if calling:
        out.append("Already calls all of these steps (use or fix this first): " + " / ".join(
            f"`{r['name']}` ({_where(r)})" for r in calling))
    if near:
        out.append("Existing entries with a similar name or description: " + " / ".join(
            f"`{r['name']}` ({r['kind']})" for r in near))
    return out


def proposal(c: dict) -> str:
    """'Combine these into a new API', written from the command lines alone — no model.

    What varied between repeats becomes the new call's arguments; what stayed fixed is
    folded in; a value one step wrote and a later step read is the hand-off the new call
    does itself. Deterministic, so it can be reported and reproduced.
    """
    runs = [r for r in c.get("runs", []) if all(r)]
    names = [k.split("/")[-1] for k in c["steps"]]
    lines = [f"Combine these into one new API: " + " → ".join(f"`{n}`" for n in names),
             f"You have run them by hand in this order {c['times']} times ({c['first']}–{c['last']}, about "
             f"{c['minutes_by_hand']} min inside the repeats alone, plus one turn per step)."]
    if runs:
        parsed = [[_args(cmd) for cmd in run] for run in runs]
        varying, fixed, flows = [], [], []
        for k, name in enumerate(names):
            pos_sets = {tuple(p[k][1]) for p in parsed}
            if len(pos_sets) > 1:
                varying.append(f"{k + 1}. {name} positional arguments ({_pattern([' '.join(x) for x in pos_sets])})")
            keys = list(dict.fromkeys(f for p in parsed for f in p[k][2]))
            for f in keys:
                if f == "--":
                    continue
                vals = [p[k][2].get(f, "") for p in parsed]
                if len(set(vals)) > 1:
                    varying.append(f"{k + 1}. {name} {f} ({_pattern(vals)})")
                elif f not in ("--hub-root",):
                    fixed.append(f"{k + 1}. {f} {vals[0]}".strip())
        last = parsed[-1]
        for j in range(1, len(last)):
            for fj, vj in last[j][2].items():
                for i in range(j):
                    for fi, vi in last[i][2].items():
                        if vi and "/" in vi and fi != fj and vj and (vj.startswith(vi) or vi.startswith(vj)) \
                                and fi not in ("--hub-root",):
                            flows.append(f"{fj} of step {j + 1} reads the output of {fi} of step {i + 1}")
        if varying:
            lines.append("Arguments that changed every time (= the new API's arguments): " + " / ".join(varying[:8]))
        if fixed:
            lines.append("Arguments that stayed the same (= may be fixed inside): " + " / ".join(fixed[:8]))
        if flows:
            lines.append("Hand-offs (= done inside the new API): " + " / ".join(dict.fromkeys(flows)))
        lines.append("Last run: " + " ; ".join(f"`{cmd[:160]}`" for cmd in runs[-1]))
    lines += existing(c)
    lines.append("Before writing it, search with find_api for something that already does this (workspace skills, hub tools and hub/*.py, methods and knowledge, pending promotions, experiments/); if there is one, use it or fix and extend it. If not, make one function or command that takes only the changing arguments and returns every step's verdicts, numbers and image links in one "
                 "result. Do not copy the steps' code: import and call each step's existing API (so the lower "
                 "layers stay reusable as they are). Keep the API general over state: measure the arm, object and grasp state when it is called and use that; do not bake this run's paths, poses or angles into it. Keep it easy to fix: small functions, one job each, thresholds as named arguments, tests that run without the arm. Use it from the next attempt on, and call request_promotion only after a real attempt through the combined API has succeeded (not just because it was written or its tests pass; #255, #259).")
    return "\n".join(lines)


def current(member: str) -> list[dict]:
    """The chains in this member's sessions that are active now."""
    from hub import agent_sessions
    try:
        cache = json.loads(agent_sessions.CACHE.read_text())
    except (OSError, ValueError):
        return []
    import os
    import pwd
    operator = pwd.getpwuid(os.getuid()).pw_name
    try:
        from hub import members as _members
        known = set(_members.members())
    except Exception:                                   # noqa: BLE001
        known = set()
    base = (member or "").split("-")[0]                 # "labowner-codex" asks as labowner
    out = []
    for path, entry in cache.items():
        if not entry.get("active") or not entry.get("steps"):
            continue
        home_user = path.split("/")[2] if path.startswith("/home/") else operator
        who = agent_sessions._member_from_cwd(entry.get("cwd", ""), home_user)
        if who != base and not (who == operator and base not in known):
            continue
        for c in chains(entry["steps"]):
            out.append({**c, "session": Path(path).stem[-36:]})
    return out


def _seen_path(who: str) -> Path:
    return SEEN_DIR / f"{who or 'operator'}.json"


NUDGES = ROOT / "state" / "chains_nudges.jsonl"


def attach(result, who: str):
    """Hang a chain this member keeps repeating by hand on the result.

    Shown when it first reaches MIN_REPEATS, and again each time its count doubles
    while it is still run by hand: on 10-22 a nudge at 3 repeats was read and the same
    chain ran 8 times more, so once was not enough. It goes first in the result, where
    it is read, not after the payload.
    """
    if not isinstance(result, dict):
        return result
    try:
        raw = json.loads(_seen_path(who).read_text()) if _seen_path(who).exists() else {}
        found = current(who)
    except (OSError, ValueError):
        return result
    seen = raw if isinstance(raw, dict) else {k: MIN_REPEATS for k in raw}    # older files: a list
    due = [c for c in found if c["times"] >= 2 * seen.get(" > ".join(c["steps"]), 0)]
    if not due:
        return result
    c = due[0]
    key = " > ".join(c["steps"])
    before = seen.get(key)
    note = proposal(c)
    if before:
        note = f"(Already said at {before} repeats; still run by hand.)\n" + note
    result = {"repeated_by_hand_note": note, "repeated_by_hand": c, **result}
    seen[key] = c["times"]
    try:
        SEEN_DIR.mkdir(parents=True, exist_ok=True)
        _seen_path(who).write_text(json.dumps(seen, indent=0))
        with NUDGES.open("a") as f:
            f.write(json.dumps({"unix_s": round(time.time()), "who": who, "chain": c["steps"],
                                "times": c["times"], "shown_before_at": before, "text": note},
                               ensure_ascii=False) + "\n")
    except OSError:
        pass
    return result


ESCALATE_AFTER = 2              # repeats after a nudge before it becomes a directive
QUIET_RETIRE_S = 1800.0         # a chain not run for this long while the session works: folded or dropped
ESCALATIONS = ROOT / "state" / "chains_escalations.json"


def _shown(member: str) -> dict:
    """The highest count each chain was shown at, over every name this member uses."""
    out: dict = {}
    for path in SEEN_DIR.glob(f"{member}*.json"):
        if path.stem.split("-")[0] != member:
            continue
        try:
            raw = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        for k, v in (raw.items() if isinstance(raw, dict) else ((k, MIN_REPEATS) for k in raw)):
            out[k] = max(out.get(k, 0), v)
    return out


def escalate() -> list[dict]:
    """No person in the loop: a nudge that was read and not acted on becomes a directive.

    A chain shown to a member and then run ESCALATE_AFTER more times by hand is posted
    as a directive for that member — it rides on every hub result until acknowledged
    (hub/directives.py). Acknowledging is not enough: if the chain keeps growing after
    the acknowledgement, a new directive is posted. One that is followed — the chain
    stops for QUIET_RETIRE_S while the session goes on — retires itself. Run by
    agent_sessions --watch on every scan, so it does not depend on which code an
    agent's MCP server loaded.
    """
    from hub import directives
    try:
        state = json.loads(ESCALATIONS.read_text())
    except (OSError, ValueError):
        state = {}
    now = time.time()
    actions = []
    members = {}
    for c in _active_chains():
        members.setdefault(c["member"], []).append(c)
    for member, found in members.items():
        shown = _shown(member)
        # one directive per member at a time, for the chain that costs most; the rest wait
        found.sort(key=lambda c: (c["last"], len(c["steps"]) * c["times"]), reverse=True)   # the one going on now
        busy = any(k.startswith(f"{member}|") and not r.get("retired") for k, r in state.items())
        for c in found:
            key = " > ".join(c["steps"])
            sk = f"{member}|{key}"
            rec = state.get(sk)
            # only a chain still being run: one last run an hour ago was already folded
            # (2026-10-22: turn_and_review > rotation_journey, last 15:02, was sent at 15:59
            # and Codex answered that it had been merged long before)
            recent = now - c.get("last_s", now) < QUIET_RETIRE_S
            # Said in the session as soon as it is seen, not after a tool-result nudge was
            # ignored: those nudges were never acted on, so waiting for two more repeats
            # after one meant nothing was said for hours (2026-10-22 17:47-21:00).
            # A chain retired earlier is said again only once it has grown since.
            fresh = rec is None or (rec.get("retired") and c["times"] >= rec["times"] + ESCALATE_AFTER)
            if _hook_said(member, key, c["times"]):
                continue                                # hub/chain_hook.py said it as the repeat began
            if fresh and not busy and recent:
                busy = True
                told = (f"(Already said at {shown[key]} repeats; still run by hand.)\n" if key in shown
                        and c["times"] > shown[key] else "")
                body = told + proposal(c) + "\nWhen done, acknowledge_directive. This is withdrawn automatically once the repeats stop."
                d = directives.post("hub (repeated steps)", body, member=member)
                said = _say(c, told + proposal(c))
                state[sk] = {"directive": d["id"], "times": c["times"], "last_run": c["last"], "since": now}
                actions.append({"posted": d["id"], "member": member, "chain": c["steps"], "text": body,
                                "said": said})
            elif rec and not rec.get("retired"):
                live_ids = {d["id"] for d in directives.all_directives()}
                acked = rec["directive"] in live_ids and any(
                    a["who"].split("-")[0] == member for d in directives.all_directives()
                    if d["id"] == rec["directive"] for a in d["acknowledged_by"])
                if c["times"] > rec["times"]:
                    rec.update(times=c["times"], last_run=c["last"], since=now)
                    if acked and rec["directive"] in live_ids:
                        # acknowledged, still run by hand: say it again
                        directives.retire(rec["directive"])
                        d = directives.post("hub (repeated steps)", "(Acknowledged, but still run by hand.)\n"
                                            + proposal(c), member=member)
                        rec["directive"] = d["id"]
                        said = _say(c, "(Acknowledged, but still run by hand.)\n" + proposal(c))
                        actions.append({"reposted": d["id"], "member": member, "chain": c["steps"], "said": said})
    # retire what was followed: the chain no longer seen, or not grown for a while
    current = {f"{c['member']}|{' > '.join(c['steps'])}" for cs in members.values() for c in cs}
    for sk, rec in list(state.items()):
        if rec.get("retired"):
            continue
        if sk not in current or now - rec["since"] > QUIET_RETIRE_S:
            directives.retire(rec["directive"])
            rec["retired"] = now
            actions.append({"retired": rec["directive"], "chain": sk})
    try:
        ESCALATIONS.write_text(json.dumps(state, ensure_ascii=False, indent=1))
        if actions:
            with NUDGES.open("a") as f:
                for a in actions:
                    f.write(json.dumps({"unix_s": round(now), **a}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    return actions


def _hook_said(member: str, key: str, times: int) -> bool:
    """hub/chain_hook.py stopped this member's repeat of this chain at this count or later."""
    log = ROOT / "state" / "chain_hook.jsonl"
    if not log.is_file():
        return False
    for line in log.read_text(errors="replace").splitlines()[-500:]:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("member") == member and " > ".join(e.get("chain", [])) == key and e.get("times", 0) >= times:
            return True
    return False


def _say(c: dict, text: str) -> dict | None:
    """Also say it in the session itself, as a user message (Codex app-server only).

    What a person types is acted on; what rides on a tool result is read as data. The
    message is marked [hub auto] so the log never passes the hub off as the person.
    """
    if c.get("agent") != "codex" or not c.get("log"):
        return None
    try:
        from hub import codex_say
        thread = codex_say.thread_for_session(c["log"])
        return codex_say.say(thread, text, why="chains.escalate") if thread else {"not_loaded": c["log"]}
    except Exception as exc:                            # noqa: BLE001 - the directive still stands
        return {"error": str(exc)[:200]}


def _active_chains() -> list[dict]:
    """Chains in every active session, with the member they belong to."""
    import os
    import pwd
    from hub import agent_sessions
    operator = pwd.getpwuid(os.getuid()).pw_name
    try:
        cache = json.loads(agent_sessions.CACHE.read_text())
    except (OSError, ValueError):
        return []
    out = []
    for path, entry in cache.items():
        if not entry.get("active") or not entry.get("steps"):
            continue
        home_user = path.split("/")[2] if path.startswith("/home/") else operator
        member = agent_sessions._member_from_cwd(entry.get("cwd", ""), home_user)
        if member == operator:
            continue                                    # not a workspace session (e.g. the hub's own)
        agent = "claude" if "/.claude/" in path else "codex"
        out += [{**c, "member": member, "agent": agent, "log": path} for c in chains(entry["steps"])]
    return out


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--log", type=Path, help="one session log, read whole, any age")
    a = p.parse_args()
    if a.log:
        steps = []
        with a.log.open(errors="replace") as f:
            for line in f:
                steps += [[t, k, c] for t, k, c in steps_in(line)]
        # a past session: slide the window over it and keep every chain it ever had
        seen, out = set(), []
        for t, *_ in steps[::10]:
            for c in chains(steps, now=t + WINDOW_S / 2):
                k = " > ".join(c["steps"])
                if k not in seen:
                    seen.add(k)
                    out.append(c)
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    from hub import agent_sessions
    try:
        cache = json.loads(agent_sessions.CACHE.read_text())
    except (OSError, ValueError):
        cache = {}
    for path, entry in cache.items():
        found = chains(entry.get("steps", []))
        if found:
            print(Path(path).name, json.dumps(found, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
