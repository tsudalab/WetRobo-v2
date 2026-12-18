"""One operator-authorized signed 0.05-rad wrist trial, checked 2026-10-12.

Requalifies contradictory registry evidence through the public roll API only.
Temporarily registers q6 for one trial under an existing exclusive lease, saves
the original profile and restores it in finally, including on a motion refusal.
No gain, torque, tracking or geometric threshold is changed. Historical motion
is evidence for a diagnostic, not a claim of current actuator reliability.
"""
import argparse
import contextlib
import hashlib
import json
from pathlib import Path
import sys
import time

import numpy as np


@contextlib.contextmanager
def temporary_profile(path, replacement, output):
    original = path.read_bytes()
    (output/'original_profile.json').write_bytes(original)
    changed = (json.dumps(replacement, indent=2)+'\n').encode()
    temp = path.with_name(path.name+'.commissioning.tmp')
    temp.write_bytes(changed); temp.replace(path)
    try:
        yield
    finally:
        if path.read_bytes() != changed:
            raise RuntimeError('Profile changed concurrently; original saved, refusing overwrite')
        temp.write_bytes(original); temp.replace(path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--reviewed-views', type=Path, required=True)
    p.add_argument('--history', type=Path, required=True)
    p.add_argument('--arm', default='arm1')
    p.add_argument('--camera', default='side')
    p.add_argument('--direction', choices=['positive', 'negative'], default='positive')
    p.add_argument('--execute-authorized-trial', action='store_true')
    a = p.parse_args()
    angle_rad = .05 if a.direction == 'positive' else -.05
    if not a.execute_authorized_trial:
        raise RuntimeError('Explicit one-shot commissioning authorization flag required')
    a.output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(a.hub_root))
    from hub import identity
    from hub.motion import Arm
    if not identity.load_token(a.arm):
        raise RuntimeError('Existing caller lease required; acquire does not occur here')
    profile_path = a.hub_root/'arms'/f'{a.arm}.json'
    original = profile_path.read_bytes()
    profile = json.loads(original)
    if 5 in profile.get('driven_joints', []):
        raise RuntimeError('This experiment expects the previously disabled sixth joint')
    history = json.loads(a.history.read_text())
    measured = np.array(history['final_q'])-np.array(history['start_q'])
    if history['joint'] != 5 or history['status'] != 'complete' or not .02 < measured[5] < .06 or max(abs(measured[:5])) > .001:
        raise RuntimeError('Historical isolated sixth-joint movement evidence invalid')
    proposal = json.loads((Path(__file__).parent/'limit_profile_proposal.json').read_text())
    profile['limits'].update(proposal['proposed_limits_fields'])
    profile['driven_joints'] = sorted(profile['driven_joints']+[5])
    profile['driven_joints_note'] = f'TEMPORARY operator-authorized single {angle_rad:+.2f}rad response trial; original restored after attempt. Evidence and outcome: '+str(a.output)
    report = {'kind':'one_shot_public_roll_commissioning', 'operator_authorized':True,
              'angle_rad':angle_rad, 'started_unix_s':time.time(), 'hardware_dispatch_attempted':False,
              'history':str(a.history), 'history_sha256':hashlib.sha256(a.history.read_bytes()).hexdigest(),
              'historical_q6_response_rad':float(measured[5]), 'profile_restored':False}
    arm = None
    try:
        with temporary_profile(profile_path, profile, a.output):
            arm = Arm(a.arm)
            report['before'] = arm.state()
            reviewed = json.loads(a.reviewed_views.read_text())
            newest = max(f['frame_unix_s'] for f in reviewed['frames'])
            if not reviewed.get('stationary') or not 0 <= time.time()-newest <= 300:
                raise RuntimeError('Reviewed stationary camera evidence aged out')
            if max(abs(arm.q()-np.array(reviewed['after']['q_rad']))) > .0015:
                raise RuntimeError('Current arm no longer matches reviewed empty-hand retreat')
            if arm.gripper() < .45:
                raise RuntimeError('Expected reviewed partially open empty jaws')
            report['hardware_dispatch_attempted'] = True
            report['result'] = arm.roll_tool(float(np.degrees(angle_rad)), a.camera)
            report['response_validated'] = bool(report['result']['ok'])
    except BaseException as exc:
        report['error'] = str(exc)
        report['error_type'] = type(exc).__name__
        if hasattr(exc, 'report'):
            report['refusal_report'] = exc.report
    finally:
        report['profile_restored'] = profile_path.read_bytes() == original
        if arm is not None:
            report['after'] = arm.state()
            report['measured_joint_delta_rad'] = (np.array(report['after']['q_rad'])-np.array(report['before']['q_rad'])).tolist()
        report['finished_unix_s'] = time.time()
        (a.output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps(report))
    if not report.get('response_validated') or not report['profile_restored']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
