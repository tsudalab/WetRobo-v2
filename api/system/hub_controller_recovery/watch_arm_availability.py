"""Observe public lease availability without acquiring or commanding an arm.

Created 2026-10-24 during held-object recovery. find_api searched lease/status
polling; this calls the existing leases.queue_status API.
It preserves the caller's existing queue presence. Availability is only a
handoff notification, never evidence of payload support or permission to move.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def observe(leases, arm, viewer):
    queue = leases.queue_status(arm, viewer=viewer)[arm]
    return {"unix_s": time.time(), "queue": queue,
            "available_to_viewer": queue["held_by"] is None
            and queue["kept_for"] in (None, viewer)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hub-root", type=Path, required=True)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--viewer", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--interval-s", type=float, default=30)
    parser.add_argument("--duration-s", type=float, default=1800)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub import leases
    args.output.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + args.duration_s
    with args.output.open("x") as output:
        while True:
            try:
                record = observe(leases, args.arm, args.viewer)
            except Exception as exc:
                record = {"unix_s": time.time(), "observation_error": str(exc)}
            line = json.dumps(record)
            output.write(line + "\n")
            output.flush()
            print(line, flush=True)
            if record.get("available_to_viewer"):
                return 0
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                print(json.dumps({"status": "observation_window_ended",
                                  "unix_s": time.time()}), flush=True)
                return 2
            time.sleep(min(args.interval_s, remaining))


if __name__ == "__main__":
    raise SystemExit(main())
