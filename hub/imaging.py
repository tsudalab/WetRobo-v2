"""The microscope's "imaging done" signal: the PC that takes the pictures tells the bench.

An agent that has put a sample on the microscope says so and then waits; the imaging
PC (or, where there is none yet, a person or the --auto-after stand-in) says when the
pictures are taken. This is lab environment, the same in every lab, so a task that
waits for imaging is written against these calls and nothing else.

    agent:  from hub import imaging
            imaging.request("flask-2")            # on the stage, waiting for imaging
            imaging.wait_done(timeout_s=600)      # -> {"done": True, "waited_s": ...}
    PC:     python3 hub/imaging.py done [--sample flask-2]
            curl -X POST http://<hub>:8090/imaging/done -d '{"sample": "flask-2"}'
    here:   python3 hub/imaging.py --auto-after 20     # no imaging PC: done 20 s after each request
            python3 hub/imaging.py status

A done that arrives while nothing waits is kept and answers the next request only if it
came after that request: an old signal never releases a new sample. Everything is
logged to state/imaging.jsonl.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "imaging.json"
LOG = ROOT / "state" / "imaging.jsonl"
POLL_S = 0.2


def _log(entry: dict) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def status() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {"state": "idle"}


def _write(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    os.replace(tmp, STATE)


def request(sample: str = "", by: str = "") -> dict:
    """The sample is on the stage: ask for imaging. Returns the request."""
    now = time.time()
    state = {"state": "waiting", "id": f"{int(now * 1000)}", "sample": sample, "by": by,
             "requested_s": now}
    _write(state)
    _log({"event": "request", **state})
    return state


def done(sample: str = "", by: str = "pc") -> dict:
    """Imaging finished (the PC's command). Marks the waiting request done."""
    now = time.time()
    state = status()
    if state.get("state") == "waiting":
        if sample and state.get("sample") and sample != state["sample"]:
            state["sample_mismatch"] = sample
        else:
            state.pop("sample_mismatch", None)
            state.update(state="done", done_s=now, done_by=by, waited_s=round(now - state["requested_s"], 3))
    else:
        state = {**state, "state": state.get("state", "idle"), "late_done_s": now, "late_done_by": by}
    _write(state)
    _log({"event": "done", "sample": sample, "by": by, "unix_s": now, "matched": state.get("done_s") == now,
          "request": state.get("id")})
    return state


def wait_done(timeout_s: float = 600.0, request_id: str | None = None) -> dict:
    """Block until the current (or the given) request is done, or the timeout passes."""
    start = time.time()
    rid = request_id or status().get("id")
    while True:
        state = status()
        if rid and state.get("id") != rid:
            return {"done": False, "reason": "a newer request replaced this one", "request": rid}
        if state.get("state") == "done":
            # Older running PC/monitor processes may still write the former
            # done+sample_mismatch representation. It is not this sample's done.
            if state.get("sample_mismatch"):
                return {"done": False, "request": rid,
                        "reason": "completion named a different sample",
                        "sample_mismatch": state["sample_mismatch"]}
            return {"done": True, "request": rid, "sample": state.get("sample"),
                    "waited_s": state.get("waited_s"), "by": state.get("done_by")}
        if state.get("state") != "waiting":
            return {"done": False, "reason": "nothing is waiting for imaging; call request() first"}
        if time.time() - start >= timeout_s:
            return {"done": False, "reason": "timeout", "request": rid,
                    "waiting_s": round(time.time() - state["requested_s"], 1)}
        time.sleep(POLL_S)


def request_and_wait(sample: str = "", by: str = "", timeout_s: float = 600.0,
                     request_id: str | None = None) -> dict:
    """Request imaging once and wait, or resume waiting for an explicit request.

    Reuse audit2026-10-28: find_api found imaging, flask-cycles and the microscope
    commissioning skill; none composed this request-ID-bound handoff. Call the
    existing request/wait_done APIs. No motion, pose, camera transform or local
    copy of the signal protocol. A timeout is unfinished imaging, not permission
    to retrieve a sample. Persist the returned request ID before resuming.
    Tested with isolated state files only; no physical imaging-cycle claim.
    """
    requested_now = request_id is None
    observed = request(sample, by=by) if requested_now else status()
    rid = observed['id'] if requested_now else request_id
    record = observed if observed.get('id') == rid else {'id': rid, 'sample': sample}
    if (observed.get('id') == rid and sample and observed.get('sample')
            and sample != observed['sample']):
        waited = {'done': False, 'request': rid,
                  'reason': 'sample does not match the imaging request'}
    else:
        waited = wait_done(timeout_s=timeout_s, request_id=rid)
    return {'done': waited['done'], 'requested_now': requested_now,
            'request': record, 'wait': waited}


def auto(after_s: float, loops: int | None = None) -> None:
    """Stand-in for an imaging PC: every request is done after_s seconds after it was made."""
    n = 0
    while loops is None or n < loops:
        n += 1
        state = status()
        if state.get("state") == "waiting" and time.time() - state["requested_s"] >= after_s:
            done(state.get("sample", ""), by=f"auto-after-{after_s:g}s")
        time.sleep(POLL_S)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["done", "request", "status", "wait", "request-wait"], default="status")
    parser.add_argument("--sample", default="")
    parser.add_argument("--timeout", type=float, default=600.0)
    parser.add_argument("--request-id", help="Resume this request without issuing another imaging request")
    parser.add_argument("--auto-after", type=float, default=None)
    args = parser.parse_args()
    if args.auto_after is not None:
        print(f"imaging stand-in: done {args.auto_after:g} s after each request (Ctrl-C to stop)", flush=True)
        auto(args.auto_after)
        return 0
    if args.command == "done":
        out = done(args.sample, by=os.environ.get("USER", "pc"))
    elif args.command == "request":
        out = request(args.sample, by=os.environ.get("USER", ""))
    elif args.command == "wait":
        out = wait_done(args.timeout, request_id=args.request_id)
    elif args.command == "request-wait":
        out = request_and_wait(args.sample, by=os.environ.get("USER", ""),
                               timeout_s=args.timeout, request_id=args.request_id)
    else:
        out = status()
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
