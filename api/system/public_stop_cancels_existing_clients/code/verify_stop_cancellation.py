"""Verify public stop cancels an existing RPC client without requesting movement.

Created 2026-10-24. Reuses hub.armclient.connect/stop and read-only feedback.
The sole actuation is public stop holding the measured current position.
Authentication and a deliberately nonexistent method probe routing only; no
joint target, gain, gripper or Cartesian movement is requested by this script.
Requires the caller's existing lease; never acquires/resets/releases an arm.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def verify(*, hub_root, arm, output):
    sys.path.insert(0, str(hub_root))
    from hub import armclient, identity
    from hub.rt.rpc import RPCException
    token = identity.load_token(arm)
    if not token:
        raise RuntimeError('Existing own lease token required')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    report = dict(arm=arm, started_s=time.time(), requested_movement=False)
    def save():
        (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    client = armclient.connect(arm, token=token)
    side = armclient._profile(arm).get('side', 'right')
    read = getattr(client, f'get_{side}_joint_positions')
    try:
        report['before_q_rad'] = list(map(float, read()))
        report['stop'] = armclient.stop(arm, 'verify cancellation of existing client; no movement trial')
        save()
        for name, attr, kwargs in [('reauth', '__auth__', {'token':token}),
                                   ('nonexistent_command', '__stop_probe_never_implemented__', {})]:
            try:
                client._send_get(attr, [], kwargs)
                report[name] = dict(refused=False)
            except RPCException as exc:
                if exc.exception_type != "<class 'PermissionError'>":
                    raise
                report[name] = dict(refused=True, error=exc.message)
            save()
        report['after_q_rad'] = list(map(float, read()))
        report['max_joint_change_rad'] = max(abs(a-b) for a,b in
            zip(report['before_q_rad'], report['after_q_rad']))
        report['cancellation_verified'] = all(report[key]['refused'] for key in
            ('reauth','nonexistent_command')) and 'cancelled by stop' in report['reauth']['error']
        report['limitation'] = 'Routing and current hold verified; no moving-arm stop latency or flask transfer tested.'
    except Exception as exc:
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        client.socket.close(linger=0)
        client.context.term()
        report['elapsed_s'] = time.time()-report['started_s']
        save()
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('hub-root', 'arm', 'output'):
        p.add_argument('--'+key, required=True)
    print(json.dumps(verify(**vars(p.parse_args()))))
