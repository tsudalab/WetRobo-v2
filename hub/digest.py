"""What changed at the bench in the last day, for the people: once a day on the
monitor (/digest) and, when a Slack incoming webhook is configured
(state/secrets/slack.json, set with python3 hub/slackpost.py set-webhook), in the lab's channel.

Agents already share through the knowledge index and tool results; this is for the
humans — a member who worked elsewhere today catches up in a minute.

Written in Japanese for the lab's channel (operator, 2026-11-11: "make this one Japanese"): fixed headings
in Japanese, and the entries the agents wrote in English translated by the local Codex CLI just before
posting (untranslated if that fails). It also lists the promotions taken into the common tree (api/) and, for a lab with
a second bench, that bench's own digest (site.json "digest_remote": {"host": ..., "hub": ...}).

It says nothing about the paper (operator, 2026-11-24: "write nothing about the paper"): an entry that
mentions it is left out here, the translator is told to leave such entries out, and slackpost leaves
out any such line once more on the way to the channel (slackpost.without_paper).

    build(hours=24)  -> markdown
    publish()        -> writes state/digest/<date>.md, posts to Slack if configured
    --daily-at HH:MM -> loop for the supervisor
"""
from __future__ import annotations

import json
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "digest"


def _since(hours: float) -> float:
    return time.time() - hours * 3600


def _new_areas(since_s: float) -> list[str]:
    """Areas opened with new_area: "<name>/ — <who>: <what belongs there>", and what looked similar then."""
    from hub import areas
    out = []
    for r in areas.opened_since(since_s):
        alike = r.get("similar_at_the_time") or []
        out.append(f"`api/{r['name']}/` — {r['by']}：{r['what']}" + (f"（似ていた分野：{', '.join(alike)}）" if alike else ""))
    return out


def _new_units(since_s: float) -> list[str]:
    """Folders (units) that did not exist in the common tree before: "<area>/<unit> — <who>".

    Operator, 2026-12-02: an agent may start a new folder inside an area without asking — the hook only stops it
    when something that does the same job is already there — so the look at what was started is here, afterwards.
    A unit in other/ is one no area fitted: several of a kind there are the sign that an area is missing."""
    log = subprocess.run(["git", "log", f"--since=@{int(since_s)}", "--diff-filter=A", "--name-only",
                          "--format=%x00%an", "--", "api/"], cwd=str(ROOT), capture_output=True, text=True,
                         timeout=60).stdout
    started: dict[str, str] = {}
    for block in log.split("\x00")[1:]:
        who, _, files = block.partition("\n")
        for line in files.splitlines():
            parts = line.strip().split("/")
            if len(parts) >= 4 and parts[0] == "api" and parts[1] not in ("tasks", "knowledge"):
                started["/".join(parts[1:3])] = who.strip()       # the log is newest first: the oldest adder stays
    if not started:
        return []
    from hub import credits
    old = credits._old_paths()                           # a unit moved by the re-layout of 2026-12-01 is not new
    out = []
    for unit, who in sorted(started.items()):
        if not (ROOT / "api" / unit).is_dir():           # started and merged into another unit since
            continue
        before = subprocess.run(["git", "log", f"--until=@{int(since_s)}", "-1", "--format=%h", "--", f"api/{unit}",
                                 *old.get(unit, [])],
                                cwd=str(ROOT), capture_output=True, text=True, timeout=60).stdout.strip()
        if not before:
            who = credits.SAME_PERSON.get(who.lower(), who)
            out.append(f"`api/{unit}` — {who}" + ("（どの分野にも入らなかった）" if unit.startswith("other/") else ""))
    return out


def _new_skills(since_s: float) -> list[str]:
    """<area>/<unit> of every skill in the common tree with a file added or changed since."""
    from hub import apitree
    log = subprocess.run(["git", "log", f"--since=@{int(since_s)}", "--name-status", "--format=", "--", "api/"],
                         cwd=str(ROOT), capture_output=True, text=True, timeout=60).stdout
    touched = {"/".join(line.split("\t")[1].split("/")[1:3]) for line in log.splitlines()
               if line[:1] in "AM" and line.count("/") >= 3 and line.split("\t")[1].startswith("api/")}
    with_skill = {f"{md.parts[-3]}/{md.parts[-2]}" for md in apitree.skills(ROOT / "api")}
    names = sorted(touched & with_skill)
    return names


def _pending_approvals() -> list[str]:
    out = []
    try:
        from hub import calibrate
        for cam, st in calibrate.status(live=False).items():
            perm = st.get("permission") or {}
            if perm.get("asked") and not perm.get("granted_by"):
                out.append(f"カメラ `{cam}` を校正してよいか（{perm.get('asked')} に質問。理由: {perm.get('why')}） "
                           f"`python3 hub/calibrate.py --allow {cam}` / `--decline {cam}`")
            if st.get("awaiting_approval"):
                a = st["awaiting_approval"]
                out.append(f"カメラ `{cam}` の校正結果が承認待ち（{a.get('proposed_by')}、{a.get('proposed')}）: "
                           f"`python3 hub/calibrate.py --approve {cam}`")
    except Exception:                                   # noqa: BLE001
        pass
    try:
        from hub import promote
        for r in promote.pending():
            out.append(f"昇格申請 `{r['id']}`（{r['member']}）: {', '.join(r['paths'])} — {r['summary'][:100]}")
    except Exception:                                   # noqa: BLE001
        pass
    try:
        from hub import designs
        for d in designs.listing():
            if d.get("status") == "proposed":
                out.append(f"3D プリント部品の提案 `{d.get('name')}`")
    except Exception:                                   # noqa: BLE001
        pass
    return out


def _trials(since_s: float) -> list[str]:
    from hub import taskqueue
    out = []
    for task in taskqueue.board():
        for t in taskqueue.trials(task["name"]):
            if (t.get("started_s") or 0) >= since_s:
                out.append(f"`{task['name']}` {t['mode']}: {'成功' if t['success'] else '失敗'}"
                           + (f" ({t['failure_phase']})" if t.get("failure_phase") else ""))
    return out


def _knowledge(since_s: float) -> tuple[list[str], list[str]]:
    from hub import knowledge
    policies, rules = [], []
    for e in knowledge.entries():
        if (e.get("created_s") or 0) < since_s or e["status"] != "active":
            continue
        line = f"[{e['id']}] {e['title'][:90]}"
        (policies if e["kind"] == "policy" else rules).append(line)
    return policies, rules


def _notes(since_s: float, tags: tuple[str, ...]) -> list[str]:
    from hub import notes
    out = []
    for n in notes.read(limit=300, since_s=since_s):
        body = n.get("body") or ""
        if any(body.startswith(t) for t in tags):
            out.append(f"{time.strftime('%H:%M', time.localtime(n['unix_s']))} {body[:180]}")
    return out


def _promotions(since_s: float) -> list[str]:
    """Promotions taken into api/ (commits "Promote from <member>: <paths>")."""
    log = subprocess.run(["git", "log", f"--since=@{int(since_s)}", "--grep=^Promote from", "--format=%ad\t%s",
                          "--date=format:%m/%d %H:%M"], cwd=str(ROOT), capture_output=True, text=True, timeout=60).stdout
    out = []
    for line in log.splitlines():
        when, _, subject = line.partition("\t")
        member, _, paths = subject[len("Promote from "):].partition(": ")
        out.append(f"{when} {member} → shared: {paths[:160]}")
    return out


def _remote(hours: float) -> list[str]:
    """Another bench's digest of the same day (site.json "digest_remote"), as its lines."""
    try:
        site = json.loads((ROOT / "site" / "registry" / "site.json").read_text())
        spec = site.get("digest_remote") or {}
        if not spec.get("host"):
            return []
        from hub import shipper
        cmd = (f"cd {spec.get('hub', '~/src/google/wetrobo-hub')} && "
               f"~/miniforge3/envs/robot-test/bin/python3 hub/digest.py --hours {hours:g} --print")
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20", spec["host"], cmd],
                           env=shipper.ssh_env(), capture_output=True, text=True, timeout=120)
        lines = [l for l in r.stdout.splitlines() if l.startswith("- ") or l.startswith("## ")]
        return [l[2:] if l.startswith("- ") else f"（{l[3:]}）" for l in lines][:25] or ["（変化なし）"]
    except Exception as exc:                            # noqa: BLE001
        return [f"（取得できませんでした: {str(exc)[:80]}）"]


def translate_ja(text: str, timeout_s: float = 240) -> str:
    """The digest in natural Japanese by the local Codex CLI; the input unchanged if that fails."""
    import os
    import tempfile
    prompt = ("Translate this lab digest (markdown) into natural Japanese for the lab members. Keep the markdown "
              "structure, every `code` span, file name, command, number, id and person/machine name exactly as "
              "they are; translate only the prose. Leave out any entry that is about a research paper (writing "
              "it, its figures, experiments run for it, code released for it). Output only the translated "
              "markdown.\n\n" + text)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out.md"
            env = {**os.environ, "PATH": f"{Path.home() / '.local/bin'}:{os.environ.get('PATH', '')}"}
            subprocess.run(["codex", "exec", "--skip-git-repo-check", "-s", "read-only", "-C", tmp, "-o", str(out), prompt],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout_s, env=env)
            ja = out.read_text().strip() if out.is_file() else ""
        return ja + "\n" if ja.startswith("#") else text
    except Exception:                                   # noqa: BLE001
        return text


def _contradictions(since_s: float) -> list[str]:
    path = ROOT / "state" / "contradictions.jsonl"
    if not path.is_file():
        return []
    out = []
    for line in path.read_text().splitlines():
        try:
            c = json.loads(line)
        except ValueError:
            continue
        if c.get("unix_s", 0) >= since_s and not c.get("resolved"):
            out.append(f"{c.get('summary', '')[:200]}")
    return out


def _without_paper(items: list[str]) -> list[str]:
    """The entries that say nothing about the paper (slackpost.about_paper). Of the other bench's lines,
    a heading "（…）" left with nothing under it goes too."""
    from hub import slackpost
    kept = [i for i in items if not slackpost.about_paper(i)]
    if len(kept) == len(items):
        return items
    marker = lambda s: s.startswith("（") and s.endswith("）")
    return [item for k, item in enumerate(kept)
            if not (marker(item) and (k + 1 == len(kept) or marker(kept[k + 1])))]


def build(hours: float = 24.0, remote: bool = True) -> str:
    since = _since(hours)
    policies, rules = _knowledge(since)
    site = json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    remote_name = ((site.get("digest_remote") or {}).get("name") or "もう一つのベンチ") if remote else None
    sections = [
        ("人の判断待ち", _pending_approvals()),
        ("共有に取り込まれた昇格", _promotions(since)),
        ("新しく出来た分野（最上位のフォルダ）", _new_areas(since)),
        ("新しく出来たフォルダ（unit）", _new_units(since)[:30]),
        ("新しく追加・更新された共有スキル", [f"`api/{s}`" for s in _new_skills(since)]),
        ("再生と提出された試行", _trials(since)),
        ("記録された決定（方針）", policies),
        ("新しいルールと発見", rules[:15]),
        ("レビューで見つかった食い違い（未解決）", _contradictions(since)),
        ("校正とカメラの出来事", _notes(since, ("[calibration]",))[-8:]),
        ("確認したほうがよい失敗・拒否", _notes(since, ("[calibration withdrawn]", "[scheduler]"))[-6:]),
    ]
    if remote_name:
        sections.append((f"{remote_name} の様子", _remote(hours)))
    day = time.strftime("%Y-%m-%d")
    lines = [f"# WetRobo 日次まとめ — {day}（直近 {hours:.0f} 時間）", ""]
    for title, items in sections:
        items = _without_paper(items)
        if not items:
            continue
        lines += [f"## {title}", ""] + [f"- {i}" for i in items] + [""]
    if len(lines) <= 2:
        lines.append("ベンチに変化はありませんでした。")
    return "\n".join(lines) + "\n"


def _slack(text: str) -> dict:
    site = json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    url = site.get("slack_webhook_url")
    if not url:
        return {"posted": False, "reason": "no slack_webhook_url in site/registry/site.json"}
    body = json.dumps({"text": text[:39000]}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return {"posted": resp.status == 200}


def publish(hours: float = 24.0) -> dict:
    from hub import slackpost
    text, _ = slackpost.without_paper(translate_ja(build(hours)))      # the file is what gets posted
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{time.strftime('%Y-%m-%d')}.md"
    path.write_text(text)
    # The raw digest (lists of pending approvals, rule numbers, calibration log lines) is kept as the file
    # but no longer goes to the lab channel unless site/registry/site.json says "digest_post": true. Operator,
    # 2026-11-25: the 18:00 posts of 11/24 and 11/25 were not good; the channel gets a written summary
    # instead (what was done, how it works, what is not done yet), posted with hub/slackpost.py say.
    site = json.loads((ROOT / "site" / "registry" / "site.json").read_text())
    if site.get("digest_post") is not True:
        return {"written": str(path), "slack": {"posted": False, "reason": "digest_post is off in site/registry/site.json"},
                "chars": len(text)}
    try:
        slack = slackpost.post_text(text)
    except Exception as exc:                            # noqa: BLE001
        slack = {"posted": False, "reason": str(exc)[:160]}
    return {"written": str(path), "slack": slack, "chars": len(text)}


def latest() -> str:
    files = sorted(OUT.glob("*.md")) if OUT.is_dir() else []
    return files[-1].read_text() if files else build()


def main() -> int:
    import argparse
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--daily-at", help="HH:MM local; loop and publish once a day")
    p.add_argument("--hours", type=float, default=24.0)
    p.add_argument("--print", action="store_true")
    a = p.parse_args()
    if a.print:
        print(build(a.hours))
        return 0
    if not a.daily_at:
        print(json.dumps(publish(a.hours), indent=2))
        return 0
    hh, mm = (int(x) for x in a.daily_at.split(":"))
    while True:
        now = time.localtime()
        target = time.mktime((now.tm_year, now.tm_mon, now.tm_mday, hh, mm, 0, 0, 0, -1))
        if target <= time.time():
            target += 86400
        time.sleep(max(30, target - time.time()))
        print(json.dumps({"unix_s": round(time.time()), **publish(a.hours)}), flush=True)


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
