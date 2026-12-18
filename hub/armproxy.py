"""Lease enforcement in front of one arm's RPC server.

The kit's RPC server executes whatever reaches its port; with several agents in
one lab that is the whole problem. The proxy owns the public port, the server is
moved to a loopback-only backend port, and the rule is simple:

* reading is open to everyone — status, joint angles, torque, cameras;
* commanding motion requires the lease token for this arm, checked against the
  same SQLite table the scheduler uses;
* stopping is open to everyone, always, and is executed by the proxy itself so it
  cannot be turned into a way to move the arm somewhere else;
* a stop cancels every authenticated connection before holding, so a caller still
  streaming cannot overwrite the hold; the same connection may authenticate again
  with its lease and carry on (no extra hurdle after a stop — operator, 2026-10-24);
* stopping the *server* is refused — the supervisor owns process lifetime.

Clients authenticate by calling the pseudo-attribute `__auth__` once per
connection (`hub/armclient.py` does it for you).
"""
from __future__ import annotations

import argparse
import pickle
import sys
import time
from pathlib import Path

import zmq

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import leases, registry  # noqa: E402

READ_PREFIXES = ("get_", "is_", "has_")
ALWAYS_ALLOWED = {"__auth__", "__stop__"}


def is_read_only(message: dict) -> bool:
    if message.get("req") in ("is_callable", "dir"):
        return True
    if message.get("req") != "get":
        return False
    attr = message.get("attr", "")
    return attr.startswith(READ_PREFIXES)


def refusal(text: str) -> bytes:
    return pickle.dumps({"type": "exception", "content": {
        "exception": "<class 'PermissionError'>", "message": text,
        "traceback": "refused by the WetRobo hub arm proxy\n"}})


def result(value) -> bytes:
    return pickle.dumps({"type": "result", "content": value})


class Backend:
    """One REQ socket to the real server, recreated if a call times out."""

    def __init__(self, context: zmq.Context, port: int, timeout_ms: int):
        self.context, self.port, self.timeout_ms = context, port, timeout_ms
        self.socket = self._connect()

    def _connect(self) -> zmq.Socket:
        socket = self.context.socket(zmq.REQ)
        socket.setsockopt(zmq.RCVTIMEO, self.timeout_ms)
        socket.setsockopt(zmq.SNDTIMEO, self.timeout_ms)
        socket.setsockopt(zmq.LINGER, 0)
        socket.connect(f"tcp://127.0.0.1:{self.port}")
        return socket

    def call(self, payload: bytes) -> bytes:
        try:
            self.socket.send(payload)
            return self.socket.recv()
        except zmq.error.Again:
            self.socket.close()
            self.socket = self._connect()
            return pickle.dumps({"type": "exception", "content": {
                "exception": "<class 'TimeoutError'>",
                "message": f"arm server did not answer within {self.timeout_ms} ms",
                "traceback": ""}})

    def get(self, attr: str, *args, **kwargs):
        reply = pickle.loads(self.call(pickle.dumps(
            {"req": "get", "attr": attr, "args": list(args), "kwargs": kwargs})))
        if reply["type"] == "exception":
            raise RuntimeError(reply["content"]["message"])
        return reply["content"]


def hold_now(backend: Backend, side: str) -> dict:
    """Command the arm to hold exactly where it is, then drop to holding gains."""
    import numpy as np
    q = np.asarray(backend.get(f"get_{side}_joint_positions"), float)
    backend.get(f"set_{side}_joint_target", q, gripper_target=None, preview_time=0.2)
    backend.get(f"set_{side}_gain", np.full(6, 2.5), np.full(6, 0.2))
    return {"stopped": True, "held_at_q_rad": [round(v, 5) for v in q.tolist()]}


def serve(profile: dict, timeout_ms: int) -> int:
    arm, side = profile["name"], profile.get("side", "right")
    context = zmq.Context()
    front = context.socket(zmq.ROUTER)
    front.bind(f"tcp://0.0.0.0:{profile['rpc_port']}")
    backend = Backend(context, profile["backend_port"], timeout_ms)
    # None marks a connection cancelled by stop, not an expired/released lease.
    tokens: dict[bytes, str | None] = {}
    print(f"proxy for {arm}: public {profile['rpc_port']} -> backend "
          f"{profile['backend_port']}", flush=True)

    while True:
        identity, _, payload = front.recv_multipart()
        try:
            message = pickle.loads(payload)
        except Exception:  # noqa: BLE001 - a malformed frame is not fatal
            front.send_multipart([identity, b"", refusal("unreadable request")])
            continue

        attr = message.get("attr", "")
        if attr == "__auth__":
            token = (message.get("kwargs") or {}).get("token") or \
                    (message.get("args") or [None])[0]
            if token and leases.check(arm, str(token)):
                tokens[identity] = str(token)
                reply = result({"authenticated": True, "arm": arm})
            else:
                reply = refusal(f"that token does not hold the lease on {arm}")
            front.send_multipart([identity, b"", reply])
            continue

        if attr == "__stop__":
            # Cancel writers even if holding or logging fails. Otherwise the next
            # queued command from an active streaming caller overwrites the hold.
            for connection in tokens:
                tokens[connection] = None
            try:
                payload_out = result(hold_now(backend, side))
                conn = leases.connect()
                leases.log(conn, arm, "stop", "via arm proxy",
                           (message.get("kwargs") or {}).get("reason", ""))
                conn.close()
            except Exception as exc:  # noqa: BLE001 - report, never crash the proxy
                payload_out = refusal(f"stop failed: {type(exc).__name__}: {exc}")
            front.send_multipart([identity, b"", payload_out])
            continue

        if message.get("req") == "stop":
            front.send_multipart([identity, b"", refusal(
                "stopping the arm server is the supervisor's job; "
                "use __stop__ to hold the arm")])
            continue

        if is_read_only(message):
            front.send_multipart([identity, b"", backend.call(payload)])
            continue

        token = tokens.get(identity)
        if token and leases.check(arm, token):
            front.send_multipart([identity, b"", backend.call(payload)])
            continue

        lease = leases.all_leases().get(arm)
        who = f"held by {lease['holder']}" if lease else "not leased by anyone"
        front.send_multipart([identity, b"", refusal(
            f"{attr} moves {arm}, which is {who}. Acquire a lease and authenticate "
            f"(hub/cli.py acquire {arm}, then connect through hub/armclient.py). "
            f"Reading and __stop__ need no lease.")])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--arm", required=True)
    parser.add_argument("--timeout-ms", type=int, default=15000)
    args = parser.parse_args()
    profiles = {a["name"]: a for a in registry.arms()}
    if args.arm not in profiles:
        parser.error(f"unknown arm {args.arm}")
    return serve(profiles[args.arm], args.timeout_ms)


if __name__ == "__main__":
    raise SystemExit(main())
