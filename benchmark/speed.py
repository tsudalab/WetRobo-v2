"""How fast a model server is, apart from any task: the numbers that say where a set-up loses time.

    python3 benchmark/speed.py run --models qwen38-27b-rtx6000 --label "bf16, no prefix cache"
    python3 benchmark/speed.py report [--markdown]

benchmark/run.py says whether a model does the bench's tasks; this says what the server under it gives:

- one stream: tokens written per second with nothing else running (what one agent waits for);
- streams at once (1, 4, 8, 16): total and per-stream tokens per second (a watcher or a checker beside the
  worker is free as long as the per-stream number holds);
- a long prompt twice: the second read is near zero when the server keeps a prefix cache (an agent's turns
  repeat the whole conversation so far);
- one agent-like turn as the model is configured: tokens and seconds spent before the first action (a model
  that thinks at length before `list_arms` shows here).

A model is an entry of site.json "local_models" (base_url, model, optional "request" added to every request).
"plain_request" in the entry is what makes this model answer without thinking (for the first three numbers,
which measure the server, not the model's habits); without it the model's own "request" is used.
Rows go to state/benchmark/speed.jsonl; `label` says what was different about the server that day (precision,
flags): the model's name alone does not.

2026-12-07, the first use: Qwen3.8-27B in full precision on one RTX PRO 6000 wrote 26 tokens/s, four streams
at once 25 each, read the same 32k tokens in 8.5 s twice (no prefix cache), and spent 887 tokens (35 s) before
a first action that takes 14 tokens with thinking off.
"""
from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
RESULTS = ROOT / "state" / "benchmark" / "speed.jsonl"
STREAMS = (1, 4, 8, 16)
TURN = [{"role": "system", "content": "You operate a lab robot through tools. Answer with the next single action as JSON: "
                                      "{\"tool\": name, \"arguments\": {...}}. Tools: list_arms(), acquire_arm(arm), "
                                      "run_python(code), snapshot_all(arm), release_arm(arm), finish(report)."},
        {"role": "user", "content": "With arm1 at its working pose: take a picture, open the gripper fully, take a picture "
                                    "again, close the gripper, take a picture again, then release the arm. What is your first action?"}]


def ask(conf: dict, messages: list, max_tokens: int, request: dict | None = None, timeout_s: float = 600.0) -> dict:
    body = {"model": conf["model"], "messages": messages, "max_tokens": max_tokens,
            "temperature": float(conf.get("temperature", 0.2)), **(request or {})}
    req = urllib.request.Request(conf["base_url"].rstrip("/") + "/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json", "Authorization": f"Bearer {conf.get('api_key', 'unused')}"})
    started = time.time()
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        out = json.loads(resp.read())
    usage = out.get("usage") or {}
    return {"s": time.time() - started, "in": usage.get("prompt_tokens") or 0, "out": usage.get("completion_tokens") or 0}


def _essay(i: int) -> list:
    return [{"role": "user", "content": f"Write exactly 300 words describing step {i} of how a laboratory robot arm "
                                        "should carry a capped tube between two racks. Plain prose."}]


def measure(conf: dict, streams=STREAMS, long_entries: int = 1500) -> dict:
    """The four measurements against one server. Each request is a different text (no cache helps), except the
    long prompt, which is sent twice on purpose."""
    plain = conf.get("plain_request") or conf.get("request") or {}
    out: dict = {}
    ask(conf, _essay(0), 16, plain)                                       # the first request after a start is slow
    one = ask(conf, _essay(1), 400, plain)
    out["one_stream_tok_s"] = round(one["out"] / one["s"], 1)
    out["streams"] = {}
    warm = [threading.Thread(target=lambda i=i: ask(conf, _essay(900 + i), 16, plain)) for i in range(2)]
    for t in warm:                                      # the first requests that run side by side are slow by themselves
        t.start()                                       # (2026-12-07: the first batch of four took 120 s, then 13 s; later ones 5 s)
    for t in warm:
        t.join()
    for n in streams:
        got: list = [None] * n

        def go(i, n=n, got=got):
            try:
                got[i] = ask(conf, _essay(1000 * n + i), 300, plain)
            except Exception as exc:                    # noqa: BLE001 - a stream that failed is counted as such
                got[i] = {"error": f"{type(exc).__name__}: {exc}"[:120]}
        started = time.time()
        threads = [threading.Thread(target=go, args=(i,)) for i in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        wall = time.time() - started
        ok = [g for g in got if g and "out" in g]
        total = sum(g["out"] for g in ok)
        out["streams"][str(n)] = {"ok": len(ok), "wall_s": round(wall, 1), "total_tok_s": round(total / wall, 1),
                                  "per_stream_tok_s": round(total / wall / max(1, len(ok)), 1)}
    stamp = time.time()                                                    # a text no earlier run has sent
    long = f"Notes of {stamp}: " + " ".join(f"entry {i}: the arm moved {i % 17} mm and the gripper read {i % 9} mm." for i in range(long_entries))
    question = [{"role": "user", "content": long + "\n\nHow many entries are there? Answer with one number."}]
    first, second = ask(conf, question, 8, plain), ask(conf, question, 8, plain)
    out["long_prompt"] = {"tokens": first["in"], "first_s": round(first["s"], 2), "second_s": round(second["s"], 2),
                          "read_tok_s": round(first["in"] / first["s"]) if first["s"] else None}
    turn = ask(conf, TURN, 1500, conf.get("request") or {})
    out["first_action"] = {"tokens": turn["out"], "s": round(turn["s"], 1)}
    return out


def run(model_name: str, conf: dict, label: str = "") -> dict:
    row = {"when": time.strftime("%Y-%m-%d %H:%M"), "unix_s": round(time.time()), "model": model_name,
           "served_as": conf["model"], "label": label}
    try:
        row.update(measure(conf))
    except Exception as exc:                            # noqa: BLE001 - a server that is not there is a row too
        row["error"] = f"{type(exc).__name__}: {exc}"[:300]
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    with RESULTS.open("a") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return row


def rows() -> list[dict]:
    try:
        return [json.loads(line) for line in RESULTS.read_text().splitlines() if line.strip()]
    except OSError:
        return []


def show(found: list[dict], markdown: bool = False) -> str:
    head = ["when", "model", "set-up", "1 stream tok/s", "4 at once (each)", "16 at once (total)", "long prompt 1st / 2nd s",
            "first action tok / s"]
    data = [head]
    for r in found:
        if r.get("error"):
            data.append([r["when"], r["model"], r.get("label") or "-", r["error"][:40], "-", "-", "-", "-"])
            continue
        s, lp, fa = r.get("streams") or {}, r.get("long_prompt") or {}, r.get("first_action") or {}
        data.append([r["when"], r["model"], r.get("label") or "-", str(r.get("one_stream_tok_s")),
                     str((s.get("4") or {}).get("per_stream_tok_s", "-")), str((s.get("16") or {}).get("total_tok_s", "-")),
                     f"{lp.get('first_s', '-')} / {lp.get('second_s', '-')} ({lp.get('tokens', '-')} tok)",
                     f"{fa.get('tokens', '-')} / {fa.get('s', '-')}"])
    if markdown:
        return "\n".join("| " + " | ".join(row) + " |" + ("\n|" + "---|" * len(head) if i == 0 else "") for i, row in enumerate(data))
    widths = [max(len(row[i]) for row in data) for i in range(len(head))]
    return "\n".join("  ".join(cell.ljust(w) for cell, w in zip(row, widths)) for row in data)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--models", required=True, help="comma-separated names from site.json local_models")
    r.add_argument("--label", default="", help="what is different about the server today (precision, flags)")
    rep = sub.add_parser("report")
    rep.add_argument("--markdown", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "report":
        print(show(rows(), a.markdown))
        return 0
    import run as bench
    known = bench.models()
    for name in [x for x in a.models.split(",") if x]:
        if name not in known:
            raise SystemExit(f"no model called {name} in site.json local_models: {', '.join(known)}")
        print(json.dumps(run(name, known[name], a.label)), flush=True)
    print(show(rows()))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    raise SystemExit(main())
