"""Bounded local image correction toward a reviewed cap hover, 2026-10-17.

Use the measured image Jacobian and runtime vertical together: align the actual
visual fingertip midpoint while keeping a declared support-height hypothesis.
Camera registration is untouched. A 50 mm bound shortens a large correction;
fresh visual evidence is required before another call. Public motion checks and
contact-load guard own execution. This is not an automatic grasp or release.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--fit',type=Path,required=True)
    p.add_argument('--target',type=Path,required=True)
    p.add_argument('--validation-probe',type=Path,required=True)
    p.add_argument('--target-raw',nargs=2,type=float,required=True)
    p.add_argument('--hover-m',type=float,required=True)
    p.add_argument('--table-point',nargs=2,type=float,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--execute',action='store_true')
    p.add_argument('--reviewed-hover-probe-tolerance-px',type=float,default=2,
        help='Explicit task review: <=3px at >=30mm hover, <=4px only at50mm hover; never certifies calibration or grasp')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub import clearance
    fit=json.loads(a.fit.read_text());latest=Path(fit['rows'][-1]['capture'])
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'calibrate/position_calibration'))
    from probe_image_goal import validated_reference
    probe=json.loads(a.validation_probe.read_text());probe_fit=json.loads(Path(probe['fit']).read_text())
    validated_reference(probe_fit)
    if (fit['baseline_sha256']!=probe_fit['baseline_sha256'] or fit['selection']!=probe_fit['selection'] or
        not np.array_equal(fit['jacobian_px_per_m'],probe_fit['jacobian_px_per_m'])):
        raise RuntimeError('Map changed after validation probe')
    measured_probe=next((r for r in fit['rows'] if Path(r['capture']).resolve()==(a.validation_probe.parent/'pose').resolve()),None)
    if measured_probe is None:raise RuntimeError('Actual probe observation missing')
    goal_error=float(np.linalg.norm(np.array(measured_probe['anchor_px'])-probe['target_image_px']))
    tolerance=a.reviewed_hover_probe_tolerance_px
    if not 2<=tolerance<=4 or (tolerance>2 and a.hover_m<.03) or (tolerance>3 and a.hover_m<.05):
        raise ValueError('Reviewed exception is limited to3px at30mm or4px at50mm hover; no grasp/contact authority')
    if goal_error>tolerance:raise RuntimeError('Actual independent image-goal probe failed')
    observation=json.loads((latest/'report.json').read_text());arm=Arm(observation['after']['arm'])
    if not 0<=time.time()-observation['frame_s']<120:raise RuntimeError('Fresh tracked observation required')
    if np.max(abs(arm.q()-observation['after']['q_rad']))>.0015:raise RuntimeError('Pose changed since tracking')
    if np.linalg.norm(np.array(arm.tool_axis())-observation['tool_axis'])>.035:raise RuntimeError('Tool direction changed')
    if not 0<=a.hover_m<=.05:raise ValueError('Hover must be 0--50 mm')
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    target=json.loads(a.target.read_text())['selections']['body_front_hypothesis']['point_robot_m']
    camera_data=np.load(latest/'frame.npz');h,w=camera_data['rgb'].shape[:2]
    j=np.array(fit['jacobian_px_per_m']);anchor=np.array(fit['rows'][-1]['anchor_px'])
    pixel_goal=np.array(a.target_raw)*[w-1,h-1]+j@(up*a.hover_m)
    jaw=clearance.jaw_point(arm);tip=np.array(jaw['jaw_tip_m'])
    vertical_delta=float((np.array(target)-tip)@up+a.hover_m)
    matrix=np.vstack([j,up]);rhs=np.r_[pixel_goal-anchor,vertical_delta]
    if np.linalg.cond(matrix/np.linalg.norm(matrix,axis=1)[:,None])>30:raise RuntimeError('Ill-conditioned image/height system')
    delta=np.linalg.solve(matrix,rhs);full=delta.copy();distance=np.linalg.norm(delta)
    if distance<.01:raise RuntimeError('Correction below public deadband; review in place')
    if distance>.05:delta*=.05/distance
    a.output.mkdir(parents=True,exist_ok=False)
    report=dict(fit=str(a.fit),target=str(a.target),validation_probe=str(a.validation_probe),probe_goal_error_px=goal_error,
        reviewed_hover_probe_tolerance_px=tolerance,calibration_2px_passed=bool(goal_error<=2),before=arm.state(),anchor_px=anchor.tolist(),
        pixel_goal=pixel_goal.tolist(),vertical_delta_m=vertical_delta,full_delta_m=full.tolist(),
        delta_m=delta.tolist(),bounded=bool(distance>.05),motion_commanded=False,
        limitation='Height and visually selected tip-centre hypotheses; no camera/model correction or grasp proof.')
    command=[sys.executable,str(Path(__file__).resolve().parents[2]/'calibrate/position_calibration/move_capture.py'),
        '--hub-root',str(a.hub_root),'--arm',arm.name,'--camera',observation['camera'],
        '--delta',*map(str,delta),'--axis-reference',str(latest/'report.json'),
        '--table-point',*map(str,a.table_point),'--output',str(a.output/'move'),
        '--observation-output',str(a.output/'observation')]
    if a.execute:command+=['--execute']
    report['command']=command;(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    with (a.output/'move.log').open('w') as log:
        result=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
    if (a.output/'move/report.json').exists():
        moved=json.loads((a.output/'move/report.json').read_text());report['motion_commanded']=moved['motion_commanded']
    report['returncode']=result.returncode;(a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2));raise SystemExit(result.returncode)


if __name__=='__main__':main()
