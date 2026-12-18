"""Reconnect one stalled hub camera broker through its running supervisor.

First checked 2026-10-16. Terminates only the verified camera-specific camd
process, never an arm process. Saves before/after metadata and leaves ordinary
supervisor ownership intact. Fresh frames alone do not establish valid depth:
--diagnostic-reason records reviewed evidence for reconnecting a fresh but
inconsistent stream. Reconnection does not certify sensor accuracy.

Reuse audit 2026-10-28: find_api found hub.camd, hub.supervisor and this adapter.
Extend this adapter's reason handling; leave process ownership to the supervisor.
camd owns image acquisition but exposes no request to reconnect a still-publishing
stream after a reviewed depth fault. This adapter only signals its verified
camera PID and waits for the existing supervisor; it does not implement a broker.
"""
import argparse
import json
import os
from pathlib import Path
import signal
import time


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--diagnostic-reason')
    a=p.parse_args()
    meta_path=a.hub_root/'state/frames'/f'{a.camera}.json'
    before=json.loads(meta_path.read_text())
    if not before.get('error') and time.time()-before['unix_s']<2 and not a.diagnostic_reason:
        raise RuntimeError('Stream is healthy; no restart needed')
    pid_info=json.loads((a.hub_root/'state/pids'/f'camd_{a.camera}.json').read_text())
    pid=int(pid_info['pid'])
    argv=Path(f'/proc/{pid}/cmdline').read_bytes().decode().strip('\0').split('\0')
    expected=str(a.hub_root/'hub/camd.py')
    if expected not in argv or '--camera' not in argv or argv[argv.index('--camera')+1]!=a.camera:
        raise RuntimeError('PID is not the intended camera broker')
    report=dict(camera=a.camera,before=before,old_pid=pid,command=argv,motion_commanded=False,
                diagnostic_reason=a.diagnostic_reason)
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    os.kill(pid,signal.SIGTERM)
    deadline=time.monotonic()+30
    history=[]
    while time.monotonic()<deadline:
        time.sleep(1)
        current=json.loads(meta_path.read_text())
        if not current.get('error') and time.time()-current['unix_s']<1:
            history.append(current)
            if len(history)>=3 and history[-1]['frames_published']>history[0]['frames_published']:
                break
    report.update(after=current,fresh_samples=history,recovered=len(history)>=3,
        completed_s=time.time())
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
