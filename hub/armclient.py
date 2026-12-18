"""Connect to an arm through the hub: same RPC object, with the lease attached.

    from hub.armclient import connect
    arm = connect("arm1")          # uses the token written by `wetrobo acquire`
    arm.get_right_joint_positions()
    arm.set_right_joint_target(q)  # allowed, because the lease was presented

Reading works without a lease. Motion does not. `stop()` always works, for anyone.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hub import registry  # noqa: E402

STATE = ROOT / "state"


def _profile(arm: str) -> dict:
    profiles = {a["name"]: a for a in registry.arms()}
    if arm not in profiles:
        raise KeyError(f"unknown arm {arm}; have {sorted(profiles)}")
    return profiles[arm]


def connect(arm: str, token: str | None = None, timeout_ms: int = 15000,
            host: str = "localhost"):
    """An RPCClient already authenticated for `arm`, if a token is available."""
    profile = _profile(arm)
    from hub.rt.rpc import RPCClient

    client = RPCClient(host, profile["rpc_port"], timeout_ms=timeout_ms)
    # A request the arm never answered must not hold the process at exit: with the
    # default linger, zmq waits forever to deliver it when the client is collected,
    # and the supervisor hung there while the arm proxy was down (2026-10-21).
    import zmq
    client.socket.setsockopt(zmq.LINGER, 0)
    if token is None:
        # Only ever the caller's own lease. This used to read one shared file per
        # arm, so a member's script would present whichever token was written there
        # last — including the scheduler's, in the middle of a replay.
        from hub import identity
        token = identity.load_token(arm)
    if token:
        client._send_get("__auth__", [], {"token": token})
    return client


def stop(arm: str, reason: str = "", host: str = "localhost"):
    """Hold the arm where it is. No lease, no token, no questions."""
    profile = _profile(arm)
    from hub.rt.rpc import RPCClient
    client = RPCClient(host, profile["rpc_port"], timeout_ms=15000)
    return client._send_get("__stop__", [], {"reason": reason})
