"""Compose measured landmark with shared grasp planner; first trial 2026-10-24.

No motion. Target remains measured run data; lift and tilt are hypotheses.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import math
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'experiments/bottle_to_front'))

def validate_measurement(data, *, now_s, max_age_s=120.):
    if not math.isfinite(max_age_s) or max_age_s <= 0:
        raise ValueError('Finite positive measurement age required')
    if not data.get('usable_candidate'):
        raise ValueError('Consistent reviewed landmark required')
    stamps=[v['frame_s'] for v in data.get('views',[])]
    if not stamps or not all(0<=now_s-t<=max_age_s for t in stamps):
        raise ValueError('Fresh landmark views required')
    point = data.get('point_robot_m', [])
    if len(point) != 3 or not all(math.isfinite(v) for v in point):
        raise ValueError('Finite measured 3D landmark required')


def observed_tool_correction(robot, target, tool, *, now_s, tool_landmark='jaw_tip',
                             max_age_s=120., max_correction_m=.06,
                             max_joint_change_rad=.0015, max_frame_span_s=.5):
    """Compare a reviewed current tool landmark with runtime geometry, locally.

    Added 2026-10-24. This is a same-pose translation hypothesis, never a camera
    calibration write. Ray consistency does not prove landmark identity.
    """
    import numpy as np
    limits = [max_correction_m, max_joint_change_rad, max_frame_span_s]
    if not all(math.isfinite(v) and v > 0 for v in limits):
        raise ValueError('Finite positive correction limits required')
    if tool_landmark not in ('jaw_tip', 'jaw_point'):
        raise ValueError('Tool landmark must identify tip or pad midpoint')
    validate_measurement(tool, now_s=now_s, max_age_s=max_age_s)
    validate_measurement(target, now_s=now_s, max_age_s=max_age_s)
    target_frames = {v['camera']: v['frame_s'] for v in target['views']}
    tool_frames = {v['camera']: v['frame_s'] for v in tool['views']}
    if target_frames != tool_frames or max(tool_frames.values())-min(tool_frames.values()) > max_frame_span_s:
        raise ValueError('Tool and target must use the same captured frames')
    captured = json.loads(Path(tool['capture_report']).read_text())
    before = robot.state()
    if (not captured.get('stationary') or captured['after']['arm'] != before['arm']
            or before['gripper_ratio'] < .9):
        raise ValueError('Current stationary open empty-hand review required')
    q = np.asarray(before['q_rad'], float)
    captured_q = np.asarray(captured['after']['q_rad'], float)
    if not np.isfinite(q).all() or not np.isfinite(captured_q).all() or np.max(abs(q-captured_q)) > max_joint_change_rad:
        raise ValueError('Tool observation pose changed')
    axis = np.asarray(robot.tool_axis(), float)
    offset = np.asarray(robot.profile['tool'][tool_landmark+'_link6_m'], float)
    # The current adapter exposes axial jaw landmarks. Do not silently drop a
    # different tool's transverse mounting offset.
    if offset.shape != (3,) or not np.isfinite(offset).all() or np.linalg.norm(offset[:2]) > 1e-9:
        raise ValueError('This correction requires an axial tool landmark')
    model = np.asarray(before['ee_xyz_m'], float) + offset[2]*axis
    correction = model-np.asarray(tool['point_robot_m'])
    if not np.isfinite(correction).all() or np.linalg.norm(correction) > max_correction_m:
        raise ValueError('Observed tool correction exceeds reviewed local bound')
    return dict(tool_landmark=tool_landmark, model_landmark_m=model.tolist(),
        observed_landmark_m=tool['point_robot_m'], correction_m=correction.tolist(),
        correction_norm_m=float(np.linalg.norm(correction)), before=before,
        tool_measurement=tool, calibration_changed=False,
        limitation='Manual landmark correspondence and local same-pointing hypothesis; not physical metrology or contact proof.')


def plan_from_landmark(*, hub_root, arm, measurement, output, lifts=(0.,),
                       tilts=(0.,20.,40.), yaws=(0.,), keep_axis=True,
                       solver='position_axis', max_measurement_age_s=120.,
                       tool_measurement=None, tool_landmark='jaw_tip',
                       max_tool_correction_m=.06):
    a=SimpleNamespace(**locals())
    a.output=Path(output);a.measurement=Path(measurement)
    m=json.loads(a.measurement.read_text())
    validate_measurement(m,now_s=time.time(),max_age_s=max_measurement_age_s)
    if tool_measurement is not None and not keep_axis:
        raise ValueError('Observed tool correction requires unchanged pointing')
    a.output.parent.mkdir(parents=True,exist_ok=True)
    target=a.output.with_suffix('.target.json')
    target.write_text(json.dumps({'selections':{'cap':{'point_robot_m':m['point_robot_m']}},'source':str(a.measurement)},indent=2)+'\n')
    if a.keep_axis:
        import numpy as np
        sys.path.insert(0,str(a.hub_root))
        sys.path.insert(0,str(ROOT/'experiments/molmo_er_grasp'))
        from hub.motion import Arm,SITE_IN_LINK6
        from validate_pose import plan_reviewed_approach,_pose
        from scipy.spatial.transform import Rotation
        robot=Arm(a.arm)
        axis=np.asarray(robot.tool_axis())
        up=np.asarray(robot.profile['frame']['vertical_m']);up=up/np.linalg.norm(up)
        correction = None
        if tool_measurement is not None:
            correction = observed_tool_correction(robot, m, json.loads(Path(tool_measurement).read_text()),
                now_s=time.time(), tool_landmark=tool_landmark,
                max_age_s=max_measurement_age_s, max_correction_m=max_tool_correction_m)
        shift = np.asarray(correction['correction_m']) if correction else np.zeros(3)
        a.output.mkdir(parents=True,exist_ok=False)
        r=dict(before=robot.state(),measurement=m,candidates=[],rejected=[],motion_commanded=False)
        for lift in a.lifts:
            goal=np.asarray(m['point_robot_m'])+shift+lift*up-robot.profile['tool']['jaw_point_link6_m'][2]*axis
            plan=plan_reviewed_approach(robot,goal,axis,solver=solver)
            _,rot=_pose(robot,np.array(plan['nominal_terminal_q']))
            mounted=rot@Rotation.from_euler('xyz',SITE_IN_LINK6).as_matrix().T@Rotation.from_euler('z',robot.profile['tool'].get('mount_rotation_deg',0),degrees=True).as_matrix()
            elevation=float(np.degrees(np.arcsin(abs(mounted[:,1]@up))))
            row=dict(plan=plan,tool_axis=axis.tolist(),lift_m=lift,measurement=str(a.measurement),closing_elevation_deg=elevation)
            if correction is not None: row['observed_tool_correction'] = correction
            r['candidates' if plan['valid'] else 'rejected'].append(row)
        for i,row in enumerate(r['candidates']):
            (a.output/f'candidate{i}.json').write_text(json.dumps(row,indent=2)+'\n')
        if correction is not None: r['observed_tool_correction'] = correction
    else:
        from plan_grasp import plan_grasp
        r=plan_grasp(hub_root=a.hub_root,arm=a.arm,target=target,output=a.output,
                     solver=solver,lifts=a.lifts,tilts=a.tilts,yaws=a.yaws)
    r['candidate_paths']=[str(a.output/f'candidate{i}.json') for i in range(len(r['candidates']))]
    r['measurement']=m
    r['images']=m.get('images',[])
    (a.output/'report.json').write_text(json.dumps(r,indent=2)+'\n')
    return r


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('hub-root','arm','measurement','output'):p.add_argument('--'+name,required=True)
    for name,default in [('lifts',[0.]),('tilts',[0.,20.,40.]),('yaws',[0.])]:
        p.add_argument('--'+name,nargs='+',type=float,default=default)
    p.add_argument('--keep-axis',action='store_true')
    print(json.dumps(plan_from_landmark(**vars(p.parse_args())),indent=2))

if __name__=='__main__':main()
