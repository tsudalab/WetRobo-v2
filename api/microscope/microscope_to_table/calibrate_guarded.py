"""Run native camera registration with per-move geometric checks, 2026-10-16.

Uses hub.calibrate's measured sample collection, fit and registration unchanged.
Adds fresh native/articulated path checks before each public one-pass Cartesian
move, because native calibration does not itself check paths. Every sample uses
actual feedback, so nominal waypoint accuracy is not substituted for observation.
Any refused preflight or physical fault latches this runner against further
motion, including the native finally-return; native hold remains available.
No guard, gains, workspace, lease, or collision margin is modified.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from contextlib import nullcontext


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--camera',required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--tracked-housing',type=Path,help='Reviewed baseline/polygon for temporary optical-flow detector adapter')
    a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'calibrate/position_calibration'))
    from hub import calibrate, clearance, identity, leases
    from hub.motion import Arm
    from validate_pose import plan_pose, audit_sweep
    from empirical_motion import save_observation
    from settling import wait_capture
    token=identity.load_token(a.arm)
    if not token:raise RuntimeError('Own lease required')
    leases.renew(a.arm,token)
    arm=Arm(a.arm,token=token)
    if arm.gripper()<.9:raise RuntimeError('Reviewed empty open gripper required')
    a.output.mkdir(parents=True,exist_ok=False)
    calibration=a.hub_root/'registry/calibration'/f'{a.camera}.json'
    (a.output/'calibration_before.json').write_bytes(calibration.read_bytes())
    state=dict(started_s=time.time(),before=arm.state(),status='running',moves=[])
    def save():(a.output/'report.json').write_text(json.dumps(state,indent=2)+'\n')
    save();original=Arm.move_to;halted=False
    def checked_move(instance, xyz, **kw):
        nonlocal halted
        if halted:raise RuntimeError('Calibration halted; further motion forbidden')
        folder=a.output/f'move{len(state["moves"]):02d}'
        folder.mkdir()
        row=dict(goal=list(map(float,xyz)),before=instance.state(),dispatch_attempted=False)
        state['moves'].append(row);save()
        try:
            row['plan']=plan_pose(instance,xyz)
            row['path']=clearance.check_path(instance,[xyz],camera=a.camera)
            row['audit']=audit_sweep(instance,row['plan'],a.camera,False,[],folder/'sweep')
            save()
            if not(row['plan']['valid'] and row['path']['ok'] and row['audit']['ok']):
                raise RuntimeError('Calibration preflight refused; inspect exact saved evidence')
            row['dispatch_attempted']=True;save()
            kw['passes']=1
            row['result']=original(instance,xyz,**kw)
            instance.hold();boundary=time.time()
            before=instance.state()
            frame,gate=wait_capture(instance,a.camera,after_s=boundary)
            after=instance.state()
            row['observation']=save_observation(instance,a.camera,folder/'observation',a.hub_root,frame,gate,before,after)
            row['completed_s']=time.time();save()
            return row['result']
        except Exception as exc:
            halted=True;row['error']=f'{type(exc).__name__}: {exc}';save();raise
    original_detector=calibrate.gripper_in
    def required_detection(camera):
        nonlocal halted
        seen=original_detector(camera)
        if a.tracked_housing and seen is None:
            halted=True
            raise RuntimeError('Tracked housing measurement failed; calibration must not continue without observation')
        return seen
    Arm.move_to=checked_move
    calibrate.gripper_in=required_detection
    try:
        from tracked_gripper import tracked_gripper
        with tracked_gripper(a.tracked_housing,a.output/'tracked_housing') if a.tracked_housing else nullcontext():
            state['registration']=calibrate.calibrate(a.arm,[a.camera])
        state['status']='native_registration_completed_requires_independent_validation'
    except Exception as exc:
        state['status']='interrupted';state['error']=f'{type(exc).__name__}: {exc}'
    finally:
        Arm.move_to=original
        calibrate.gripper_in=original_detector
        arm.hold();state['after']=arm.state();state['completed_s']=time.time()
        (a.output/'calibration_after.json').write_bytes(calibration.read_bytes());save()
    print(json.dumps(dict(status=state['status'],moves=len(state['moves']),registration=state.get('registration'),error=state.get('error')),indent=2))


if __name__=='__main__':main()
