"""Practise one fixed step many times and count: a step's success rate, measured on the bench.

A task run by an agent takes an hour and is one attempt; what it teaches is written down and then
not tried again (2026-12-05: of the changes look-backs had made, none had yet been followed by a
success). A drill is the opposite: the same call, the same scene, ten times in a few minutes, each
trial scored by something measured (a gripper opening, a height, a rise), and the count kept under
the unit's version, so that a change to the unit is judged by the rate before and after it.

    run(name, trial, n=10, unit=..., arm=..., reset=...)    do it n times, record every trial
    tally(name=None)                                         rates per drill and unit version
    python3 drill.py tally                                   the same, as a table

`trial(i)` does the step once and returns a dict with `ok` (true/false, decided by a measurement
it made) and whatever it measured; raising counts as a failed trial and the error is kept.
`reset(i, result)` puts the scene back to its start; if it raises, the run ends there (the scene
is no longer the drill's scene), and what was done so far is kept.

Trials are appended to <hub>/state/drills/<name>.jsonl. Nothing here moves an arm or refuses
anything: the trial does the moving, under the caller's own lease.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODE = (".py", ".js", ".sh")


def hub_root() -> Path:
    return next(p for p in HERE.parents if (p / "hub" / "motion.py").is_file())


def records_dir() -> Path:
    return hub_root() / "state" / "drills"


def unit_version(unit: str | Path | None) -> str | None:
    """A short hash of the unit's code as it is now (its .py/.js/.sh files, by name and content), so that
    trials before and after a change to the unit are counted apart. `unit` is a folder, or `area/unit`
    (looked for in the hub's api/)."""
    if unit is None:
        return None
    folder = Path(unit)
    if not folder.is_dir():
        folder = hub_root() / "api" / str(unit)
    if not folder.is_dir():
        return None
    digest = hashlib.sha256()
    for path in sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix in CODE and "__pycache__" not in p.parts
                       and not p.name.startswith("test_")):
        digest.update(str(path.relative_to(folder)).encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:10]


def wilson(ok: int, n: int, z: float = 1.96) -> list[float]:
    """The 95 % interval of a rate from ok successes in n trials: 10 of 10 is not 100 %, it is 72-100 %."""
    if n == 0:
        return [0.0, 1.0]
    p = ok / n
    centre = p + z * z / (2 * n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    low, high = (centre - half) / (1 + z * z / n), (centre + half) / (1 + z * z / n)
    return [round(max(0.0, low), 3), round(min(1.0, high), 3)]


def _member() -> str:
    try:
        root = str(hub_root())
        if root not in sys.path:
            sys.path.insert(0, root)
        from hub import identity
        return identity.current_member()
    except Exception:                                   # noqa: BLE001 - a drill without the hub's identity is still a drill
        return "unknown"


def _plain(value):
    """What json can keep of a result: numbers, text, lists and dicts; anything else by its text."""
    try:
        import numpy as np
        if isinstance(value, np.ndarray):
            return value.tolist()
        if isinstance(value, np.generic):
            return value.item()
    except ImportError:
        pass
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def run(name: str, trial, n: int = 10, *, unit: str | Path | None = None, arm: str | None = None,
        reset=None, note: str | None = None, records: Path | None = None) -> dict:
    """Do `trial(i)` n times, recording every trial; return this run's count and the drill's tally."""
    folder = Path(records) if records else records_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}.jsonl"
    run_id, version, member = f"{time.time():.0f}", unit_version(unit), _member()
    if unit is not None and Path(unit).is_dir():
        unit = f"{Path(unit).resolve().parent.name}/{Path(unit).resolve().name}"      # area/unit, wherever the copy lives
    done, ended = [], None
    for i in range(n):
        started = time.time()
        try:
            result = trial(i)
            if not isinstance(result, dict) or "ok" not in result:
                result = {"ok": False, "why": "the trial returned no `ok`", "returned": _plain(result)}
        except Exception as exc:                        # noqa: BLE001 - a trial that raises is a failed trial
            result = {"ok": False, "why": f"raised {type(exc).__name__}: {str(exc)[:300]}",
                      "traceback": traceback.format_exc()[-1500:]}
        row = {"unix_s": round(started, 2), "drill": name, "run": run_id, "trial": i, "unit": None if unit is None else str(unit),
               "unit_version": version, "arm": arm, "member": member, "ok": bool(result.get("ok")),
               "seconds": round(time.time() - started, 1), "note": note, "result": _plain(result)}
        with path.open("a") as handle:
            handle.write(json.dumps(row) + "\n")
        done.append(row)
        print(f"[drill {name}] {i + 1}/{n} {'ok' if row['ok'] else 'FAILED'}"
              f"{'' if row['ok'] else ': ' + str(result.get('why', ''))[:160]}", flush=True)
        if reset is not None:
            try:
                reset(i, result)
            except Exception as exc:                    # noqa: BLE001
                ended = f"the scene could not be put back after trial {i + 1}: {type(exc).__name__}: {str(exc)[:200]}"
                with path.open("a") as handle:
                    handle.write(json.dumps({"unix_s": round(time.time(), 2), "drill": name, "run": run_id,
                                             "run_ended": ended}) + "\n")
                break
    ok = sum(r["ok"] for r in done)
    return {"drill": name, "run": run_id, "unit": None if unit is None else str(unit), "unit_version": version,
            "trials": len(done), "ok": ok, "rate": round(ok / len(done), 3) if done else None,
            "interval_95": wilson(ok, len(done)), **({"ended_early": ended} if ended else {}),
            "why_failed": sorted({str(r["result"].get("why", ""))[:120] for r in done if not r["ok"]}),
            "record": str(path), "tally": tally(name, records=folder)}


def tally(name: str | None = None, *, records: Path | None = None) -> list[dict]:
    """Per drill and unit version, oldest first: trials, successes, rate with its 95 % interval."""
    folder = Path(records) if records else records_dir()
    rows = {}
    for path in sorted(folder.glob(f"{name or '*'}.jsonl")) if folder.is_dir() else []:
        for line in path.read_text().splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if "ok" not in r:
                continue
            key = (r["drill"], r.get("unit_version"))
            entry = rows.setdefault(key, {"drill": r["drill"], "unit": r.get("unit"), "unit_version": r.get("unit_version"),
                                          "trials": 0, "ok": 0, "first_s": r["unix_s"], "last_s": r["unix_s"],
                                          "arms": set(), "why_failed": {}})
            entry["trials"] += 1
            entry["ok"] += bool(r["ok"])
            entry["last_s"] = max(entry["last_s"], r["unix_s"])
            entry["arms"].add(r.get("arm"))
            if not r["ok"]:
                why = str((r.get("result") or {}).get("why", ""))[:80]
                entry["why_failed"][why] = entry["why_failed"].get(why, 0) + 1
    out = []
    for entry in sorted(rows.values(), key=lambda e: (e["drill"], e["first_s"])):
        entry["rate"] = round(entry["ok"] / entry["trials"], 3)
        entry["interval_95"] = wilson(entry["ok"], entry["trials"])
        entry["arms"] = sorted(a for a in entry["arms"] if a)
        out.append(entry)
    return out


def table(rows: list[dict]) -> str:
    lines = ["drill                          version     ok/trials  rate   95 % interval   last",
             "-----------------------------  ----------  ---------  -----  --------------  ----------------"]
    for r in rows:
        lines.append(f"{r['drill'][:29]:<29}  {str(r['unit_version'] or '-'):<10}  {r['ok']:>3}/{r['trials']:<5}  "
                     f"{r['rate'] * 100:>4.0f}%  {r['interval_95'][0] * 100:>3.0f}-{r['interval_95'][1] * 100:<3.0f}%        "
                     f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(r['last_s']))}")
    return "\n".join(lines)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("tally")
    t.add_argument("name", nargs="?")
    t.add_argument("--json", action="store_true")
    args = parser.parse_args()
    found = tally(args.name)
    print(json.dumps(found, indent=1) if args.json else table(found))
