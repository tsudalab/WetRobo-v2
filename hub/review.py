"""Finds the tasks somebody got working, twice a day, so nobody has to file them.

Two passes, and the order matters.

The first is arithmetic: the hub already records what every session did — leases
taken, motion logs with commanded and achieved millimetres, gripper ratios, torque
headroom. A session that held an arm, moved it, and closed the gripper onto
something is a different animal from one that held an arm and gave up, and telling
them apart needs no judgement at all.

The second pass asks an agent to read those sessions and name the task each one was
trying to do, because that part genuinely is reading comprehension. What it returns
is a *nomination*, and nothing more: the scheduler still replays the task from the
zero pose and counts the successes itself. The review cannot certify anything.

    python3 hub/review.py --since-hours 12 --nominate
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import leases, notes, taskqueue as queue  # noqa: E402

STATE = ROOT / "state"
MOTION = STATE / "motion"



LIMIT_STAMP = ROOT / "state" / "review_agent_limit.json"
CLAUDE = shutil.which("claude") or str(Path.home() / ".local/bin/claude")


def run_agent(agent: str, prompt: str, timeout_s: float, web: bool = False) -> str:
    """One agent call: Codex, or Claude when Codex is out (usage limit, failure).

    The review must not stop because one account's credit ran out. If codex reports
    its usage limit or gives nothing back, the same prompt goes to the Claude CLI on
    this machine (`claude -p`), and the switch is logged and posted on the board once
    a day. `web` lets the agent fetch pages (the weekly upstream check).
    """
    from hub import agentenv
    # The prompt goes through stdin: codex exec reads its instructions there, and a prompt of a
    # hundred thousand characters as an argument is "Argument list too long".
    done = subprocess.run(agent.split(), input=prompt, capture_output=True, text=True,
                          timeout=timeout_s, check=False, env=agentenv.agent_env())
    blob = (done.stdout or "") + (done.stderr or "")
    hit = re.search(r"usage limit[^\n\"]{0,160}", blob, re.I)
    if not hit and done.returncode == 0 and (done.stdout or "").strip():
        return done.stdout
    why = hit.group(0)[:140] if hit else f"codex exited {done.returncode} with no output"
    if hit:
        agentenv.note_codex_limit(blob)
    print(json.dumps({"unix_s": time.time(), "codex_unavailable": why, "falling_back_to": "claude"}),
          flush=True)
    _announce_fallback(why)
    return run_claude(prompt, timeout_s, web)


def run_claude(prompt: str, timeout_s: float, web: bool = False) -> str:
    """The same prompt through Claude Code in print mode; no tools unless web is asked for."""
    from hub import agentenv
    cmd = [CLAUDE, "-p", "--output-format", "text"]
    if web:
        cmd += ["--allowedTools", "WebFetch,WebSearch"]
    else:
        cmd += ["--allowedTools", ""]
    done = subprocess.run(cmd, input=prompt, capture_output=True, text=True, timeout=timeout_s,
                          check=False, env=agentenv.agent_env(), cwd=str(ROOT))
    if done.returncode != 0:
        print(json.dumps({"unix_s": time.time(), "claude_failed": (done.stderr or "")[-300:]}), flush=True)
        return ""
    return done.stdout or ""


def _announce_fallback(why: str) -> None:
    try:
        last = json.loads(LIMIT_STAMP.read_text()).get("unix_s", 0) if LIMIT_STAMP.is_file() else 0
        if time.time() - last > 86400:
            notes.post("review", f"[review] Codex is unavailable ({why}); the review runs on Claude "
                                 f"until it is back")
            LIMIT_STAMP.write_text(json.dumps({"unix_s": time.time()}))
    except OSError:
        pass


def sessions_since(hours: float) -> list[dict]:
    """Lease spans in the window, with the deterministic record of what happened."""
    cutoff = time.time() - hours * 3600.0
    events = [e for e in leases.recent_events(limit=400) if e.get("unix_s", 0) >= cutoff]
    spans: dict[str, dict] = {}
    for event in events:
        key = f"{event['arm']}:{event.get('holder', '')}"
        span = spans.setdefault(key, {"arm": event["arm"], "holder": event.get("holder", ""),
                                      "purposes": set(), "first_s": event["unix_s"],
                                      "last_s": event["unix_s"]})
        span["first_s"] = min(span["first_s"], event["unix_s"])
        span["last_s"] = max(span["last_s"], event["unix_s"])
        if event.get("detail"):
            span["purposes"].add(event["detail"])
        if event.get("purpose"):
            span["purposes"].add(event["purpose"])

    out = []
    for span in spans.values():
        # One motion log per executed segment, NDJSON without an extension. This
        # used to look for *.json and so counted zero moves for every session,
        # which meant the review could never nominate anything.
        logs = [p for p in MOTION.iterdir() if p.is_file()
                and span["first_s"] <= p.stat().st_mtime <= span["last_s"] + 120] \
            if MOTION.is_dir() else []
        span["purposes"] = sorted(span["purposes"])[:4]
        span["moves"] = len(logs)
        span["minutes"] = round((span["last_s"] - span["first_s"]) / 60.0, 1)
        out.append(span)
    return sorted(out, key=lambda s: s["last_s"], reverse=True)


# The hub's own activity is not a claim: replays are the scheduler checking a claim,
# and stop events are logged under the proxy.
NOT_CLAIMANTS = {"scheduler", "via arm proxy", "review"}


def worth_reviewing(span: dict) -> bool:
    """Skip the sessions that plainly did nothing, before spending an agent on them."""
    return (span["holder"] not in NOT_CLAIMANTS
            and span["moves"] >= 2 and span["minutes"] >= 1.0)


def nominate(spans: list[dict], agent: str, timeout_s: float) -> list[dict]:
    """Ask an agent which of these sessions was a task that worked, and name it."""
    known = sorted(p.stem for p in (ROOT / "api" / "tasks").glob("*.json"))
    prompt = (
        "You are reviewing a robot lab's own records, not deciding anything.\n"
        "Below are arm sessions from the last half day with what the hub measured.\n"
        "For each session that looks like a task somebody got WORKING, return one "
        "JSON object per line with keys: task (one of the known task names below, or "
        "a new short snake_case name), claimed_by, claim (one sentence), confidence "
        "(low|medium|high). Return nothing for sessions that were exploration, "
        "calibration, or failures. Output only JSON lines.\n\n"
        f"Known tasks: {known}\n\nSessions:\n" +
        "\n".join(json.dumps(s) for s in spans))

    completed = run_agent(agent, prompt, timeout_s)
    proposals = []
    for line in completed.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            proposal = json.loads(line)
        except json.JSONDecodeError:
            continue
        if proposal.get("task"):
            proposals.append(proposal)
    return proposals


SKIP_MARKERS = ("<environment_context>", "AGENTS.md instructions", "<user_instructions>",
                "<permissions instructions>", "# Working here")


def session_texts(hours: float, per_session_chars: int = 12000,
                  max_sessions: int = 12, mark_read: bool = False) -> list[dict]:
    """What people and their agents actually said in recent Codex sessions.

    Only the conversation — the person's messages and the agent's replies — not
    tool output, and only the tail of each session, where conclusions are. Secrets
    are redacted before anything is read. Members' sessions are included: the
    workspace instructions tell them so.
    """
    import grp
    from hub import members, shipper
    members.report()                        # a member whose work cannot be read is said, not skipped
    roots = [("operator", Path.home() / ".codex" / "sessions")]
    try:
        import pwd
        from hub import identity
        operator = pwd.getpwuid(identity.operator_uid()).pw_name
        # The operator is in the members' group too; their home is already the first root.
        roots += [(m, Path(f"/home/{m}/.codex/sessions"))
                  for m in grp.getgrnam("wetrobo").gr_mem if m != operator]
    except KeyError:
        pass
    cutoff = time.time() - hours * 3600.0
    # A session already read at this size is not read again: the same conversation
    # would otherwise be mined every run while its file stays within the window,
    # piling confirmations onto the same entries.
    seen_path = ROOT / "state" / "review_sessions_seen.json"
    try:
        seen = json.loads(seen_path.read_text())
    except (OSError, ValueError):
        seen = {}
    found = []
    for owner, root in roots:
        try:
            files = [p for p in root.rglob("*.jsonl") if p.stat().st_mtime >= cutoff]
        except OSError:
            continue
        for path in files:
            try:
                size = path.stat().st_size
            except OSError:
                continue
            already = seen.get(path.stem[-36:])
            if already == size:
                continue
            # A session that grew is read from where it was left, so a long day in one
            # session is reviewed in full, in parts, and nothing is read twice.
            start_at = int(already) if isinstance(already, (int, float)) and 0 < already < size else 0
            said = []
            session_owner = owner
            try:
                reached = size
                with path.open(errors="replace") as handle:
                    first = json.loads(handle.readline() or "{}").get("payload", {})
                    if start_at:
                        handle.seek(start_at)
                    chars = 0
                    if first.get("originator") == "codex_exec":
                        # The hub's own runs: this review, the scheduler's replays. Their
                        # transcripts are prompts the hub wrote; reading them back would
                        # feed the review its own words, and they crowd out people.
                        continue
                    if first.get("cwd") and session_owner == "operator":
                        from hub import identity
                        session_owner = identity.workspace_member(Path(first["cwd"])) or session_owner
                    while True:
                        at = handle.tell()
                        line = handle.readline()
                        if not line:
                            break
                        if chars >= per_session_chars:
                            reached = at              # continue from here next time
                            break
                        try:
                            payload = json.loads(line).get("payload", {})
                        except json.JSONDecodeError:
                            continue
                        if payload.get("type") != "message":
                            continue
                        role = payload.get("role")
                        if role not in ("user", "assistant"):
                            continue
                        content = payload.get("content")
                        text = " ".join(c.get("text", "") for c in content
                                        if isinstance(c, dict)) if isinstance(content, list) \
                            else str(content or "")
                        if not text.strip() or any(m in text for m in SKIP_MARKERS):
                            continue
                        said.append(f"{role}: {text.strip()}")
                        chars += len(text)
            except OSError:
                continue
            if said:
                part, _ = shipper.redact("\n".join(said))
                found.append({"owner": session_owner, "session": path.stem[-36:], "text": part,
                              "_size": reached, "_more": reached < size})
            elif reached == size:
                seen[path.stem[-36:]] = size            # nothing said: do not open it again
    chosen = sorted(found, key=lambda s: s["session"])[-max_sessions:]
    if mark_read:
        mark_sessions_read(chosen)
    for s in chosen:
        s.pop("_more", None)
    return chosen


def mark_sessions_read(sessions: list[dict]) -> None:
    """Record the byte offset each session was read to — after the agent has answered,
    so a crash or an empty answer does not skip what was never processed."""
    seen_path = ROOT / "state" / "review_sessions_seen.json"
    try:
        seen = json.loads(seen_path.read_text())
    except (OSError, ValueError):
        seen = {}
    for s in sessions:
        if "_size" in s:
            seen[s["session"]] = s["_size"]
    try:
        seen_path.write_text(json.dumps(seen))
    except OSError:
        pass


def refresh_methods(agent: str, timeout_s: float) -> list[dict]:
    """Once a week: is there a newer release or a successor for each method on record?

    The agent looks at the upstream links and says what changed; the note is
    appended to the record. The record's own verdict is never rewritten by this.
    """
    from hub import agentenv, methods
    due = methods.refresh_due()
    if not due:
        return []
    prompt = (
        "For each method below, check its upstream links (the model card, repository, paper) and "
        "say whether a newer release, a successor model, or a breaking change exists since the "
        "record's date, and whether anything there changes the verdict. Be concrete: version, "
        "date, what differs. If nothing changed, say 'no change'. Output one JSON object per line: "
        "{\"name\": ..., \"note\": one or two sentences}. Output only JSON lines.\n\n" +
        "\n\n".join(f"--- {m['name']} (recorded {m.get('tried_on')}, status {m['status']})\n"
                      f"{m.get('what', '')}\nverdict: {m.get('verdict', '')}\nupstream: {m.get('upstream')}"
                      for m in due))
    done = run_agent(agent, prompt, timeout_s)
    noted = []
    for line in done.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if item.get("name") and item.get("note"):
            try:
                methods.add_update(item["name"], item["note"])
                noted.append(item)
            except (KeyError, OSError, ValueError):
                pass
    if noted:
        notes.post("review", "[methods] upstream checked: " + "; ".join(
            f"{n['name']}: {n['note'][:80]}" for n in noted)[:400])
    return noted


def retire_from_git(since_s: float) -> list[dict]:
    """Commits that say 'implements #id' retire that entry; the commit is the record."""
    from hub import knowledge
    log = subprocess.run(["git", "log", f"--since=@{int(since_s)}", "--format=%h %s%n%b"],
                         cwd=str(ROOT), capture_output=True, text=True).stdout
    retired = []
    for commit, body in re.findall(r"^([0-9a-f]{7,}) (.*?)(?=^[0-9a-f]{7,} |\Z)", log, re.S | re.M):
        for entry_id in re.findall(r"implements #(\d+)", body):
            try:
                knowledge.mark_implemented(int(entry_id), f"commit {commit}", "git")
                retired.append({"id": int(entry_id), "commit": commit})
            except Exception:                           # noqa: BLE001 - already retired, or no such id
                pass
    return retired


KEEP_AND_DISCARD = (
    "What to keep — one JSON object per line, typed by kind:\n"
    "  policy: something the PERSON at the bench decided or corrected — 'light stable objects may be "
    "touched', 'judge table contact by the load, not proximity', 'take GPUs freely', 'lift first, "
    "then move sideways'. Quote their words verbatim in evidence. These matter most.\n"
    "  rule: the cause of a failure with the signal that should have been read, or an order of "
    "steps that avoided one. Phrase the general rule, not this case's numbers.\n"
    "  fact: a measured property of this bench or of an object (product name, size, material): "
    "for an object, output {\"object\": name, \"facts\": {product, maker, dims_mm, mass_g, "
    "transparent, cap_colour, fragile, grasp_notes}, \"quote\": the person's words}.\n"
    "  method: a model, planner or tool tried, with the measured result: {\"method\": name, "
    "\"what\": one sentence, \"status\": tried|in_use|superseded|rejected|interrupted, "
    "\"results\": measured outcome, \"verdict\": when to use it, \"use_instead\": ..., "
    "\"upstream\": [links]}.\n"
    "  design: when a failure's cause is a tool or fixture the bench lacks — fingers that cannot hold "
    "the object, no cradle to keep it upright, a mount, a cap tool — propose a part to 3D-print. "
    "Two targets, never mixed: target 'tool' is something that mounts on the gripper or the bench; "
    "target 'consumable' is the shape of the consumable itself (a flask, a dish, a tube — anything "
    "used and replaced; the catalogue marks them consumable: true). Never propose attaching a part "
    "to a consumable: fitting pieces to every flask is not practical. If the limitation is on the "
    "consumable's side, propose the consumable's own form — a flat grip zone, a rib, a lip, a base "
    "that cannot tip — keeping what makes it usable (cell-culture material, vented cap, sterility, "
    "volume), so it can be printed or ordered as the thing itself. Output: "
    "{\"design\": short name, \"target\": tool|consumable, \"problem\": what failed and why a part "
    "would fix it, \"part\": what to "
    "print, in one paragraph a modeller can work from, \"dims_mm\": {name: value} with every value "
    "taken from a measurement in the sessions or the catalogue below (never guessed), \"sources\": "
    "{name: where that number came from}, \"mount\": how it attaches (the stock Piper finger pads, "
    "the gripper's camera tab with two M3 inserts, the table), \"test\": the trial that would show it "
    "works, \"evidence\": a quote}. Only when the sessions show the limitation; do not invent needs.\n"
    "  tool: when a session built something reusable — a script, a function, an API on the hub's "
    "Arm — that another member could run as it is, output {\"tool\": short name, \"what\": one "
    "sentence of what it does and when to use it, \"entry\": the file to run or the method name, "
    "\"dir\": the directory it lives in relative to the owner's workspace (empty if it is already "
    "in the hub), \"owner\": who built it}. The hub copies the directory so everyone can use it.\n"
    "What to discard: anything the hub's code already enforces (listed below as implemented); "
    "notes about the agent's own scratch harness or scripts; numbers without a rule; progress "
    "narration; an error message by itself. If a finding restates an entry already in the index, "
    "do not add it: output {\"merge_into\": id, \"note\": what this session adds}. Entries marked "
    "PROTECTED are the operator's decisions: never merge into them, rewrite them or retire them, and when "
    "a session worked against one (for example, re-deriving a camera calibration by a method of its own "
    "while the protected policy says only the hub's measured procedure writes it), record that as a "
    "pitfall citing the protected entry, not as a method or rule to follow. When something a session "
    "says or measures contradicts a written claim — the arm profile's notes, a capability record, a "
    "knowledge entry, an object's facts (for example a note saying a joint is welded while a trial "
    "rotated it; a recorded 0.1 degree agreement while today's reading is 3.8) — output "
    "{\"contradiction\": one sentence, \"claim\": where it is written, \"evidence\": the session's "
    "measurement or words}; do not rewrite the claim, a person decides. When a session built something "
    "that worked and did not ask for it to be promoted, output {\"promote\": paths, \"owner\": member, "
    "\"why\": what worked}. When a session worked "
    "around a hub behaviour inside its own runner (a wrapper that stops re-commanding joints, a "
    "retry round move_to, a lower label threshold, a missing key patched locally, a guard switched "
    "off for one leg), output {\"hub_fix\": what the hub should do instead, \"where\": hub file or "
    "tool, \"evidence\": the session's words}: that is a defect in the shared code, and five "
    "replays repeating the same workaround is the review's failure, not theirs. If a session "
    "shows that an existing rule is now enforced by hub code, output {\"retire\": id, "
    "\"implemented_in\": where}. When you see how entries connect — a session's code applies a rule "
    "without enforcing it, a new finding narrows or contradicts an indexed one, two entries are about "
    "the same situation — output {\"link\": [src, dst], \"rel\": same|related|refines|contradicts|"
    "applied_in|about|from, \"note\": why}; src and dst are entry ids, or code:hub/<file>.py:<function>, "
    "tool:<name>, skill:<shared skill>, o:<object>, m:<method>, commit:<hash>. Links are cheap: add every "
    "one you can point at.\n"
    "Each policy/rule/fact line has: kind, title (≤80 chars), one_line (≤140 chars: the point, "
    "readable alone), body (one or two sentences, concrete), tags (from the vocabulary plus "
    "object and task names), task (snake_case or empty), owner (who said it), evidence (a short "
    "quote), scope ('general' if it holds on any robot of this kind in any lab, 'this_robot' if it "
    "depends on this bench). There is no limit on how many you return; return every one that "
    "passes, and merge rather than repeat. Output only JSON lines.\n")


def recent_outcomes(hours: float) -> str:
    """The end-of-task reports (report_outcome) since the last review: each carries the
    agent's hindsight, which is the densest knowledge a run produces."""
    path = ROOT / "state" / "outcomes.jsonl"
    if not path.is_file():
        return ""
    cutoff = time.time() - hours * 3600
    rows = []
    for line in path.read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("unix_s", 0) >= cutoff:
            rows.append(f"--- outcome {r.get('task')} by {r.get('member')}: {r.get('outcome')} "
                        f"(verified by {r.get('verified_by')})\nsummary: {r.get('summary', '')[:600]}\n"
                        f"hindsight: {r.get('hindsight', '')[:1500]}")
    return ("\n\nEnd-of-task reports with the agents' hindsight (turn what transfers into rules; "
            "a claimed success not verified by a person or an image is a claim):\n\n" + "\n\n".join(rows)) if rows else ""


def draw_insights(agent: str, timeout_s: float, hours: float, per_session_chars: int = 12000,
                  max_sessions: int = 12) -> list[dict]:
    """Read recent sessions for what the lab should keep, by the agreed criteria."""
    from hub import knowledge, lessons, methods, objects
    sessions = session_texts(hours, per_session_chars=per_session_chars, max_sessions=max_sessions,
                             mark_read=False)
    if not sessions:
        return []
    index = [e for e in knowledge.entries() if e["kind"] in ("policy", "rule", "fact")]
    implemented = [e for e in knowledge.entries(include_retired=True) if e.get("implemented_in")]
    prompt = (
        "Below are the conversational parts of recent robot-lab sessions (a person and their "
        "coding agent). Decide what the lab should keep from them.\n\n" + KEEP_AND_DISCARD +
        f"\nTag vocabulary: {knowledge.TAGS}\n\n"
        "Methods already on record (use these exact names for variants, sub-experiments and "
        "re-runs of them; a new name only for a genuinely different model or tool): " +
        ", ".join(m["name"] for m in __import__("hub.methods", fromlist=["listing"]).listing()) + "\n\n"
        "Already in the index (id: title — one_line):\n" +
        "\n".join(f"{e['id']}: {e['title']} — {e['one_line']}" for e in index) +
        "\n\nMeasured geometry available for dimensions (object facts; gripper from site/arms/*.json):\n" +
        json.dumps({o["name"]: o.get("facts") for o in objects.catalogue() if o.get("facts")}, ensure_ascii=False)[:1500] +
        "\n" + json.dumps({a["name"]: a.get("tool") for a in __import__("hub.registry", fromlist=["arms"]).arms()
                            if a.get("tool")}, ensure_ascii=False)[:800] +
        "\n\nImplemented by hub code (do not repeat):\n" +
        "\n".join(f"{e['id']}: {e['title']} ({e['implemented_in']})" for e in implemented) +
        "\n\n" + "\n\n".join(f"--- session {s['session']} ({s['owner']})\n{s['text']}" for s in sessions)
        + recent_outcomes(hours))
    done = run_agent(agent, prompt, timeout_s)
    if done.strip():
        mark_sessions_read(sessions)                    # processed: do not read these parts again
    added = []
    protected = lessons.protected_ids()
    for line in done.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        owner = item.get("owner") or "a session"
        author = f"review, from {owner}"
        try:
            if item.get("contradiction"):
                path = ROOT / "state" / "contradictions.jsonl"
                with path.open("a") as fh:
                    fh.write(json.dumps({"unix_s": time.time(), "summary": str(item["contradiction"])[:300],
                                         "claim": str(item.get("claim", ""))[:200],
                                         "evidence": str(item.get("evidence", ""))[:400], "by": author},
                                        ensure_ascii=False) + "\n")
                added.append(f"contradiction: {str(item['contradiction'])[:60]}")
                continue
            if item.get("promote"):
                notes.post("review", f"[promotion suggested] {item.get('owner', '?')}: {item['promote']} — "
                                     f"{str(item.get('why', ''))[:160]} (the owner's agent can request_promotion)")
                added.append(f"promotion suggested: {str(item['promote'])[:60]}")
                continue
            if item.get("hub_fix"):
                lessons.share(author, f"hub fix wanted: {str(item['hub_fix'])[:70]}", str(item["hub_fix"]),
                              evidence=str(item.get("evidence", ""))[:400], kind="rule", scope="general",
                              tags=["hub-fix", str(item.get("where", ""))[:30]],
                              one_line=f"{str(item['hub_fix'])[:100]} ({item.get('where', 'hub')})")
                added.append(f"hub fix wanted: {str(item['hub_fix'])[:60]}")
                continue
            if item.get("merge_into") in protected or item.get("retire") in protected:
                added.append(f"dropped: a merge/retire aimed at protected #{item.get('merge_into', item.get('retire'))}")
                continue
            if item.get("link"):
                # {"link": [src, dst], "rel": ..., "note": ...}: the reviewer saw how two things connect
                try:
                    from hub import links
                    src, dst = item["link"][:2]
                    if links.add(src, dst, str(item.get("rel", "related")), author, str(item.get("note", ""))[:300]):
                        added.append(f"link {src} -{item.get('rel', 'related')}-> {dst}")
                except Exception as exc:                # noqa: BLE001
                    added.append(f"link refused: {str(exc)[:60]}")
                continue
            if item.get("merge_into") is not None:
                lessons.confirm(int(item["merge_into"]), author, str(item.get("note", ""))[:300])
                added.append(f"merged into {item['merge_into']}")
            elif item.get("retire") is not None:
                knowledge.mark_implemented(int(item["retire"]), str(item.get("implemented_in", "hub code")), "review")
                added.append(f"retired {item['retire']}")
            elif item.get("method") and item.get("status"):
                existing = methods.find_similar(item["method"])
                if existing:
                    note = f"{item['status']}: {item.get('results', '')} {item.get('verdict', '')}".strip()
                    if item.get("use_instead"):
                        note += f" Use instead: {item['use_instead']}."
                    methods.add_update(existing, f"({item['method']}) " + note[:600], author)
                else:
                    methods.record(item["method"], item.get("what", ""), item["status"], author,
                                   results=item.get("results", ""), verdict=item.get("verdict", ""),
                                   use_instead=item.get("use_instead", ""), upstream=item.get("upstream"))
                added.append(f"method {item['method']}")
            elif item.get("tool") and item.get("what"):
                from hub import workspace as _ws
                existing = methods.find_similar(item["tool"])
                if existing:
                    methods.add_update(existing, f"({item['tool']}) {item['what']}"[:600], author)
                    added.append(f"tool note on {existing}")
                    continue
                methods.record(item["tool"], item["what"], "in_use", author, tags=["tool"],
                               entry=item.get("entry", ""))
                if item.get("dir") and item.get("owner"):
                    src = _ws.workspace_dir(item["owner"]) / item["dir"]
                    if src.is_dir():
                        methods.import_code(item["tool"], src)
                added.append(f"tool {item['tool']}")
            elif item.get("design") and item.get("part"):
                from hub import designs
                designs.propose(item["design"], author, item.get("problem", ""), item["part"],
                                item.get("dims_mm"), item.get("mount", ""), item.get("test", ""),
                                item.get("evidence", ""), item.get("sources"),
                                ["review", item.get("target", "tool")], target=item.get("target", "tool"))
                added.append(f"design {item['design']}")
            elif item.get("object") and isinstance(item.get("facts"), dict):
                objects.describe(item["object"], author, str(item.get("quote", "")), **item["facts"])
                added.append(f"object {item['object']}")
            elif item.get("title") and item.get("body"):
                result = lessons.share(author, item["title"], item["body"], item.get("task", ""),
                                       item.get("evidence"), item.get("scope", ""),
                                       item.get("kind", "rule"), item.get("tags"), item.get("one_line", ""))
                if result.get("shared"):
                    added.append(f"{item.get('kind', 'rule')} {item['title']}")
        except (ValueError, OSError, KeyError) as exc:
            print(json.dumps({"review_item_skipped": str(exc)[:120], "line": line[:120]}), flush=True)
    if added:
        notes.post("review", f"[knowledge] {len(added)} from sessions: " + "; ".join(added)[:300])
    return [{"title": a} for a in added]


def draw_lessons(agent: str, timeout_s: float) -> list[dict]:
    """Ask an agent to turn recurring incidents and replay feedback into lessons.

    Only pitfalls more than one run has hit are offered, so a single bad afternoon
    does not become lab doctrine. What comes back is stored as an observation, with
    the incidents it came from, and is labelled as an agent's reading wherever shown.
    """
    from hub import lessons
    recurring = [g for g in lessons.pitfalls(days=30) if g["count"] >= 2]
    feedback = []
    for path in sorted((STATE / "feedback").glob("*.json"))[-5:]:
        try:
            feedback.append(json.loads(path.read_text()))
        except (OSError, json.JSONDecodeError):
            continue
    if not recurring and not feedback:
        return []
    known = [l["title"] for l in lessons.lessons(limit=50)]
    prompt = (
        "These are problems the robot hub recorded on its own bench (facts), and the "
        "feedback from tasks that failed to reproduce. Write at most three lessons for "
        "the next person, each as one JSON object per line with keys: title (short), "
        "body (one or two sentences: when this happens, what to do instead), evidence "
        "(the pattern strings it comes from). Do not repeat a lesson already known. "
        "Output only JSON lines.\n\n"
        f"Known lessons: {known}\n\nRecurring incidents:\n" +
        "\n".join(json.dumps(g, default=str) for g in recurring) +
        "\n\nReplay feedback:\n" + "\n".join(json.dumps(f)[:1500] for f in feedback))
    done = run_agent(agent, prompt, timeout_s)
    added = []
    for line in done.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if item.get("method") and item.get("status"):
            from hub import methods
            author = f"review, from {item.get('owner') or 'a session'}"
            try:
                try:
                    methods.read(item["method"])
                    exists = True
                except KeyError:
                    exists = False
                if exists:
                    # Someone already wrote this one up; the review's reading is a note on
                    # it, not a rewrite of their verdict.
                    note = f"{item['status']}: {item.get('results', '')} {item.get('verdict', '')}".strip()
                    if item.get("use_instead"):
                        note += f" Use instead: {item['use_instead']}."
                    methods.add_update(item["method"], note[:600], author)
                else:
                    methods.record(item["method"], item.get("what", ""), item["status"], author,
                                   results=item.get("results", ""), verdict=item.get("verdict", ""),
                                   use_instead=item.get("use_instead", ""), upstream=item.get("upstream"))
                added.append(f"method {item['method']}")
            except (ValueError, OSError, KeyError):
                pass
            continue
        if item.get("title") and item.get("body") and item["title"] not in known:
            result = lessons.share("half-daily review", item["title"], item["body"], "",
                                   item.get("evidence"), "", "rule", ["pitfall"])
            if result.get("shared"):
                added.append(item["title"])
    if added:
        notes.post("review", f"[lessons] {len(added)} new: " + "; ".join(added)[:300])
    return [{"title": a} for a in added]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since-hours", type=float, default=12.0)
    parser.add_argument("--agent", default="codex exec -m gpt-6-astra")
    parser.add_argument("--timeout-s", type=float, default=600.0)
    parser.add_argument("--reread-all", action="store_true",
                        help="read every session of the window from its start, in chunks; then stop")
    parser.add_argument("--nominate", action="store_true",
                        help="run the agent pass and queue what it names; "
                             "without it, only the measured summary is printed")
    parser.add_argument("--required-clean", type=int, default=3)
    parser.add_argument("--interval-h", type=float, default=0.0,
                        help="keep running, reviewing this often; 0 means one pass")
    args = parser.parse_args()
    if args.reread_all:
        found = reread_all(args.agent, args.timeout_s, args.since_hours)
        print(json.dumps({"reread_total_added": len(found)}), flush=True)
        return 0
    if args.interval_h:
        # The supervisor restarts this process whenever the hub's code changes; a
        # restart is not a reason to review again. Pick up the schedule where it was.
        stamp = ROOT / "state" / "review_last_run.json"
        while True:
            try:
                last = float(json.loads(stamp.read_text())["unix_s"])
            except (OSError, ValueError, KeyError):
                last = 0.0
            due_in = last + args.interval_h * 3600.0 - time.time()
            if due_in > 0:
                print(json.dumps({"unix_s": time.time(), "next_review_in_min": round(due_in / 60)}), flush=True)
                time.sleep(due_in)
            try:
                stamp.write_text(json.dumps({"unix_s": time.time()}))
                review_once(args)
            except Exception as exc:              # noqa: BLE001 - report, try next time
                print(json.dumps({"unix_s": time.time(), "error": str(exc)[:300]}),
                      flush=True)
    return review_once(args)


def activity_since(hours: float) -> dict:
    """Has anything happened that a review could read? Deterministic, no agent."""
    since = time.time() - hours * 3600.0
    conn = leases.connect()
    try:
        incidents = conn.execute("SELECT COUNT(*) FROM incidents WHERE unix_s>?", (since,)).fetchone()[0]
        events = conn.execute("SELECT COUNT(*) FROM events WHERE unix_s>?", (since,)).fetchone()[0]
    finally:
        conn.close()
    talked = len(session_texts(hours, max_sessions=100))
    commits = subprocess.run(["git", "log", f"--since=@{int(since)}", "--format=%h"], cwd=str(ROOT),
                             capture_output=True, text=True).stdout.split()
    return {"sessions_with_conversation": talked, "incidents": incidents, "arm_events": events,
            "hub_commits": len(commits), "any": bool(talked or incidents or events or commits)}


def absorb_hub_changes() -> dict:
    """Code members' agents left in the hub's working tree goes on record.

    Members' agents on the operator's account can edit hub/*.py directly (today's
    contact, timed-grip and roll APIs arrived that way). Left uncommitted, it is one
    mistake from lost and invisible to the record. If it passes pyflakes it is
    committed as found, attributed to the working tree, and announced; if not, a
    note says what is broken and nothing is committed.
    """
    status = subprocess.run(["git", "status", "--porcelain", "hub/"], cwd=str(ROOT),
                            capture_output=True, text=True).stdout.rstrip("\n")
    if not status.strip():
        return {"absorbed": []}
    # porcelain lines are two status columns, a space, then the path
    files = [line[3:].strip() for line in status.splitlines() if line[3:].strip().endswith(".py")]
    if not files:
        return {"absorbed": [], "non_python": status.splitlines()[:5]}
    lint = subprocess.run([sys.executable, "-m", "pyflakes", *files], cwd=str(ROOT),
                          capture_output=True, text=True)
    errors = [l for l in lint.stdout.splitlines() if "unused" not in l]
    if errors:
        notes.post("review", f"[hub code] uncommitted changes in {', '.join(files)[:150]} do not pass "
                             f"pyflakes; not committed: {errors[0][:120]}")
        return {"absorbed": [], "errors": errors[:5]}
    subprocess.run(["git", "add", *files], cwd=str(ROOT), check=False)
    msg = ("Hub code found in the working tree, absorbed by the review\n\n"
           "Written by a member's agent directly in hub/ (see the sessions of the day); "
           "pyflakes-clean; committed as found so it is on record and in every agent's "
           "generated API section.\n\n" + "\n".join(f"- {f}" for f in files))
    done = subprocess.run(["git", "-c", "user.name=wetrobo-review", "-c", "user.email=review@wetrobo.local",
                           "commit", "-q", "-m", msg], cwd=str(ROOT), capture_output=True, text=True)
    if done.returncode == 0:
        notes.post("review", f"[hub code] absorbed uncommitted changes to {', '.join(files)[:160]}")
        return {"absorbed": files}
    return {"absorbed": [], "error": (done.stderr or done.stdout)[-200:]}


def reread_all(agent: str, timeout_s: float, hours: float, chunk: int = 40000,
               sessions_per_pass: int = 3, max_passes: int = 60) -> list[dict]:
    """Read every member session of the window from its start, in chunks, through the
    same keep/discard pass — for when earlier reviews only saw the tails."""
    seen_path = ROOT / "state" / "review_sessions_seen.json"
    try:
        seen_path.write_text("{}")
    except OSError:
        pass
    found = []
    for n in range(max_passes):
        added = draw_insights(agent, timeout_s, hours, per_session_chars=chunk, max_sessions=sessions_per_pass)
        print(json.dumps({"unix_s": time.time(), "reread_pass": n + 1, "added": [a["title"] for a in added]}),
              flush=True)
        found += added
        if not session_texts(hours, per_session_chars=chunk, max_sessions=sessions_per_pass):
            break
    return found


def review_once(args) -> int:
    # Nothing happened, nothing to review: no agent is started. Deterministic.
    activity = activity_since(args.since_hours)
    if not activity["any"]:
        print(json.dumps({"unix_s": time.time(), "skipped": f"no activity in {args.since_hours:.0f} h",
                          **{k: v for k, v in activity.items() if k != "any"}}), flush=True)
        return 0
    print(json.dumps({"unix_s": time.time(), "activity": {k: v for k, v in activity.items() if k != "any"}}),
          flush=True)
    if args.nominate:
        try:
            stamp = ROOT / "state" / "review_last_run.json"
            try:
                since = float(json.loads(stamp.read_text())["unix_s"]) - 60
            except (OSError, ValueError, KeyError):
                since = time.time() - args.since_hours * 3600
            absorbed = absorb_hub_changes()
            if absorbed.get("absorbed") or absorbed.get("errors"):
                print(json.dumps({"hub_code": absorbed}), flush=True)
            retired = retire_from_git(since)
            if retired:
                print(json.dumps({"retired_by_commits": retired}), flush=True)
            try:
                from hub import links
                linked = links.auto()
                if linked:
                    print(json.dumps({"links_added": linked}), flush=True)
            except Exception as exc:                    # noqa: BLE001 - optional pass
                print(json.dumps({"links_error": str(exc)[:200]}), flush=True)
            learned = draw_lessons(args.agent, args.timeout_s)
            print(json.dumps({"lessons_added": learned}), flush=True)
            found = draw_insights(args.agent, args.timeout_s, args.since_hours)
            try:
                checked = refresh_methods(args.agent, args.timeout_s)
                if checked:
                    print(json.dumps({"methods_checked": [n["name"] for n in checked]}), flush=True)
            except Exception as exc:          # noqa: BLE001 - optional pass
                print(json.dumps({"methods_refresh_error": str(exc)[:200]}), flush=True)
            print(json.dumps({"insights_found": found}), flush=True)
        except subprocess.TimeoutExpired:
            print(json.dumps({"error": "the lessons pass did not finish in time"}), flush=True)

    spans = sessions_since(args.since_hours)
    interesting = [s for s in spans if worth_reviewing(s)]
    print(json.dumps({"sessions": len(spans), "worth_reviewing": len(interesting)}))
    for span in interesting:
        print(json.dumps(span))

    if not args.nominate or not interesting:
        return 0

    try:
        proposals = nominate(interesting, args.agent, args.timeout_s)
    except subprocess.TimeoutExpired:
        print(json.dumps({"error": "the review agent did not finish in time"}))
        return 1

    queued = []
    for proposal in proposals:
        name = proposal["task"]
        try:
            queue.add_candidate(name, claimed_by=proposal.get("claimed_by", "review"),
                                claim=proposal.get("claim", ""),
                                source_session="half-daily review",
                                required_clean=args.required_clean)
            queued.append(name)
        except FileNotFoundError as exc:
            # A nomination the hub cannot replay is a request for a task definition,
            # not a candidate. Say so on the board rather than dropping it.
            notes.post("review", f"[needs a task definition] {name}: {exc}")
    if queued:
        notes.post("review", f"[nominated] queued for replay: {', '.join(queued)}")
    print(json.dumps({"nominated": [p.get("task") for p in proposals], "queued": queued}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
