"""`wetrobo` — the command a coding agent uses to get, keep and give back an arm.

    wetrobo arms                       what exists and what is free, right now
    wetrobo acquire arm1 --purpose "lift the flask"
    wetrobo renew arm1                 keep it (the lease expires without this)
    wetrobo release arm1               give it back
    wetrobo stop arm1                  anyone may stop an arm, lease or no lease

The token for an acquired arm is written under your own ~/.wetrobo/tokens so the other
commands can find it; pass --token to override.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import socket
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import armd, leases, registry  # noqa: E402

STATE = ROOT / "state"


def who() -> str:
    return f"{getpass.getuser()}@{socket.gethostname()}"


def token_path(arm: str) -> Path:
    from hub import identity
    return identity.token_path(arm)


def load_token(arm: str, given: str | None) -> str:
    if given:
        return given
    path = token_path(arm)
    if not path.is_file():
        raise SystemExit(f"no token for {arm}; run `wetrobo acquire {arm}` first "
                         f"or pass --token")
    return path.read_text().strip()


def cmd_arms(args) -> int:
    rows = []
    for profile in registry.arms():
        path = STATE / f"{profile['name']}.json"
        status = json.loads(path.read_text()) if path.is_file() else {}
        age = time.time() - status.get("unix_s", 0) if status.get("unix_s") else None
        lease = leases.all_leases().get(profile["name"])
        rows.append((profile["name"],
                     "free" if (status.get("reachable") and not lease)
                     else f"held by {lease['holder']}" if lease
                     else "unreachable",
                     status.get("gripper_state", "-"),
                     f"{age:.0f}s ago" if age is not None else "no status",
                     status.get("error") or ""))
    width = max((len(r[0]) for r in rows), default=4)
    for name, state, grip, age, err in rows:
        print(f"{name:<{width}}  {state:<28} {grip:<20} {age:<10} {err[:60]}")
    return 0


def cmd_who(args) -> int:
    """Who used the arms: by default the people, folded per person; --everyone adds the bench's own holders."""
    machine = {"localagent harness", "bench-upkeep", "calibration", "cable-test", "unnamed-agent"}
    rows = leases.who_used(time.time() - args.days * 86400)
    if not args.everyone:
        rows = [r for r in rows if r["holder"] not in machine and not r["holder"].startswith("claude")]
    if not rows:
        print(f"nobody in the last {args.days:g} day(s)" + ("" if args.everyone else " (--everyone for the bench's own)"))
        return 0
    per: dict[str, list[dict]] = {}
    for r in rows:
        per.setdefault(r["holder"], []).append(r)
    for holder, held in sorted(per.items(), key=lambda kv: -max(r["to_s"] for r in kv[1])):
        minutes = sum(r["to_s"] - r["from_s"] for r in held) / 60
        arms = ", ".join(sorted({r["arm"] for r in held}))
        last = time.strftime("%m-%d %H:%M", time.localtime(max(r["to_s"] for r in held)))
        print(f"{holder:<22} {len(held):3d} holdings  {minutes:6.0f} min  {arms:<16} last {last}")
        if args.detail:
            for r in held[-args.detail:]:
                span = (time.strftime("%m-%d %H:%M", time.localtime(r["from_s"])) + "-"
                        + time.strftime("%H:%M", time.localtime(r["to_s"])))
                print(f"    {span}  {r['arm']}  {r['purpose'][:70]}" + ("" if r["released"] else "  (never released)"))
    return 0


def cmd_acquire(args) -> int:
    lease = leases.acquire(args.arm, who(), args.purpose, args.ttl_s)
    STATE.mkdir(parents=True, exist_ok=True)
    token_path(args.arm).write_text(lease["token"])
    print(json.dumps({k: v for k, v in lease.items() if k != "token"}, indent=2))
    print(f"token written to {token_path(args.arm)}")
    if not args.no_reset:
        # A session starts from zero — the same rule as acquire_arm (2026-11-24).
        from hub.motion import Arm
        try:
            result = Arm(args.arm, token=lease["token"]).to_zero()
            print(f"reset: zero (at_zero={result['at_zero']}); go_home() when the task needs the working pose")
        except Exception as exc:                        # noqa: BLE001 - told, not hidden
            print(f"reset failed: {exc} — look before you move it")
    return 0


def cmd_renew(args) -> int:
    lease = leases.renew(args.arm, load_token(args.arm, args.token))
    print(f"{args.arm}: renewed, expires in {lease['ttl_s']:.0f}s")
    return 0


def cmd_release(args) -> int:
    if args.force:
        released = leases.release(args.arm, None, force_by=who())
    else:
        released = leases.release(args.arm, load_token(args.arm, args.token))
    token_path(args.arm).unlink(missing_ok=True)
    print(f"{args.arm}: {'released' if released else 'was not held'}")
    return 0


def cmd_status(args) -> int:
    profiles = {a["name"]: a for a in registry.arms()}
    if args.arm not in profiles:
        raise SystemExit(f"unknown arm {args.arm}")
    print(json.dumps(armd.read_arm(profiles[args.arm]), indent=2))
    return 0


def cmd_stop(args) -> int:
    """Hold the arm where it is. Anyone may do this; no lease is required."""
    profiles = {a["name"]: a for a in registry.arms()}
    profile = profiles[args.arm]
    import numpy as np
    from hub.rt.rpc import RPCClient
    rpc = RPCClient("localhost", profile["rpc_port"], timeout_ms=4000)
    q = np.asarray(rpc.get_right_joint_positions(), float)
    rpc.set_right_joint_target(q, gripper_target=None, preview_time=0.2)
    rpc.set_right_gain(np.full(6, 2.5), np.full(6, 0.2))
    conn = leases.connect()
    leases.log(conn, args.arm, "stop", who(), args.reason or "")
    conn.close()
    print(f"{args.arm}: holding measured pose, gains dropped to hold")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="wetrobo", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("arms").set_defaults(func=cmd_arms)

    p = sub.add_parser("who", help="who used the arms, and when")
    p.add_argument("--days", type=float, default=7.0)
    p.add_argument("--everyone", action="store_true", help="also the bench's own holders (harness, upkeep, ...)")
    p.add_argument("--detail", type=int, default=0, metavar="N", help="list each person's last N holdings")
    p.set_defaults(func=cmd_who)

    p = sub.add_parser("acquire"); p.add_argument("arm")
    p.add_argument("--no-reset", action="store_true",
                   help="do not go to zero (only to look at an arm that must not move)")
    p.add_argument("--purpose", default=""); p.add_argument("--ttl-s", type=float, default=900.0)
    p.set_defaults(func=cmd_acquire)

    p = sub.add_parser("renew"); p.add_argument("arm"); p.add_argument("--token")
    p.set_defaults(func=cmd_renew)

    p = sub.add_parser("release"); p.add_argument("arm"); p.add_argument("--token")
    p.add_argument("--force", action="store_true", help="take an arm back from someone else")
    p.set_defaults(func=cmd_release)

    p = sub.add_parser("status"); p.add_argument("arm"); p.set_defaults(func=cmd_status)
    p = sub.add_parser("stop"); p.add_argument("arm"); p.add_argument("--reason", default="")
    p.set_defaults(func=cmd_stop)

    args = parser.parse_args()
    try:
        return args.func(args)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
