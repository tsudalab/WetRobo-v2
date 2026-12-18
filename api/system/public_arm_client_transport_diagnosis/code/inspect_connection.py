"""Diagnose the configured public arm RPC without moving or acquiring a lease.

Reuse audit 2026-10-27: find_api returned hub.armproxy, hub.armd and arm_status.
arm_status already performs a live RPC read; this adds the missing transport
error before ZeroMQ reduces it to a receive timeout. It imports hub.armclient
for the actual state read. It never connects to the hardware backend or tries
alternate hosts, and does not change any robot or environment configuration.

Follow-up reuse audit: skills/verify-public-stop/SKILL.md points to
experiments/hub_controller_recovery/verify_stop_cancellation.py. That probe
requires an existing lease, authenticates, issues public stop, and tests client
cancellation. It does not expose an OS TCP denial. This diagnostic deliberately
has no lease or stop stage, so it can distinguish a local execution restriction
from a robot/proxy fault without affecting existing clients. hub.armproxy owns
lease enforcement, not caller-side diagnostics; hub.calibrate registers cameras
using arm motion and does not diagnose the caller's socket permissions.

Live result 2026-10-27: local_transport.json recorded PermissionError errno1
before RPC dispatch while MCP arm_status(fresh=true) succeeded. This diagnosed
this execution environment, not a failure of the robot service.
"""
import argparse
import json
from pathlib import Path
import socket
import sys
import time


def inspect_connection(*, port, timeout_s=2., connect=socket.create_connection,
                       read_state=None):
    """Return TCP/RPC stage errors; failed transport never dispatches an RPC."""
    started = time.monotonic()
    result = dict(host='localhost', port=port, hardware_motion=False, stages={})
    try:
        with connect(('localhost', port), timeout=timeout_s):
            pass
        result['stages']['tcp'] = dict(status='connected')
    except OSError as exc:
        result['stages']['tcp'] = dict(status='error', type=type(exc).__name__,
            errno=exc.errno, error=str(exc))
        result['status'] = 'transport_error'
    else:
        try:
            result['stages']['rpc'] = dict(status='returned', q_rad=read_state())
            result['status'] = 'read_succeeded'
        except Exception as exc:
            result['stages']['rpc'] = dict(status='error', type=type(exc).__name__,
                error=str(exc))
            result['status'] = 'rpc_error'
    result['elapsed_s'] = time.monotonic()-started
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--arm', required=True)
    parser.add_argument('--timeout-s', type=float, default=2.)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(args.hub_root))
    from hub import armclient, registry
    profile = next(p for p in registry.arms() if p['name'] == args.arm)

    def read_state():
        client = armclient.connect(args.arm, token='', timeout_ms=int(args.timeout_s*1000))
        try:
            return list(getattr(client, 'get_'+profile['side']+'_joint_positions')())
        finally:
            client.socket.close(linger=0)
            client.context.term()

    result = inspect_connection(port=profile['rpc_port'], timeout_s=args.timeout_s,
                                read_state=read_state)
    result.update(arm=args.arm, unix_s=time.time())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
