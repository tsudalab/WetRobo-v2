"""Fresh cap approach with a reachable wrist lean, created 2026-10-10.

Searches pointing directions about the measured finger-closing axis, preserving
level finger travel. Uses the public Cartesian API, frozen-joint IK validation,
and a rotation-radius bound added to the hub's swept clearance margin. Table and
target contact remain authorized, with live load and tracking guards unchanged.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
import mink
from scipy.spatial.transform import Rotation
sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, vision
from hub.motion import Arm
import target_motion


def main():
    p=argparse.ArgumentParser(); p.add_argument('--execute', action='store_true'); p.add_argument('--point',type=float,nargs=2,help='Fresh normalized cap point from current raw look frame'); args=p.parse_args()
    arm=Arm('arm1'); start=arm.q(); ee=arm.ee(); r6,origin=clearance.link6_pose(arm)
    up=np.asarray(arm.profile['frame']['vertical_m'],float); up/=np.linalg.norm(up)
    observation=target_motion.observe('side',up,'flask_cap',point=args.point)
    if not observation['ok']:
        failed=Path(__file__).with_name(f'cap-observation-failed-{time.time_ns()}.json')
        failed.write_text(json.dumps(observation,indent=2)+'\n'); print(json.dumps(observation,indent=2),flush=True)
    target_motion.require_observation(observation)
    support=np.asarray(observation['support_m']); camera=vision.to_robot('side',np.zeros((1,3)))[0]
    ray=support-camera
    # Centre of the nominal 23 mm cap on a roughly 30 mm high flat flask.
    jaw=camera+(1+.015/(ray@up))*ray
    limits=arm.ik.model.jnt_range[arm.ik.dof_ids]
    mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    site=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix()
    report={'target_before':observation,'jaw_goal_m':jaw.tolist(),'before':arm.state(),'candidates':[]}
    guard=None; dispatched=False; chosen=None
    path=Path(__file__).with_name(f'cap-approach-{time.time_ns()}.json')
    try:
        for angle in (0,15,-15,25,-25,35,-35):
            axis=Rotation.from_rotvec(r6[:,1]*np.radians(angle)).apply(r6[:,2])
            goal=jaw-axis*float(arm.profile['tool']['jaw_point_link6_m'][2])
            delta=goal-ee
            compensated=ee+np.array([delta[i]/max(arm._gain(i,delta[i]>=0),.6) for i in range(3)])
            if np.any(compensated<arm.wmin) or np.any(compensated>arm.wmax): continue
            arm.ik.update_configuration(start)
            sol,solved=arm.ik.solve_ik(mink.SE3.from_rotation_and_translation(mink.SO3.from_matrix(arm._rotation_pointing(axis)),compensated),max_iter=200,rot_eps=np.radians(1))
            sol=np.asarray(sol); fixed=[i for i in range(len(start)) if i not in arm.profile['driven_joints']]; sol[fixed]=start[fixed]
            error=float(np.linalg.norm(arm.fk(sol)-compensated))
            rotation=arm.ik.forward_kinematics().rotation().as_matrix()@site.T@mount
            axis_error=float(np.degrees(np.arccos(np.clip(rotation[:,2]@axis,-1,1))))
            level_error=float(np.degrees(np.arcsin(abs(rotation[:,1]@up))))
            valid=bool(solved and error<.002 and axis_error<2 and level_error<5 and np.all(sol>=limits[:,0]) and np.all(sol<=limits[:,1]))
            item={'lean_deg':angle,'solved':bool(solved),'error_m':error,'axis_error_deg':axis_error,'closing_axis_from_level_deg':level_error,'predicted_q_rad':sol.tolist(),'valid':valid}
            report['candidates'].append(item)
            if valid:
                total_turn=Rotation.from_matrix(rotation@r6.T).magnitude()
                radius=float(np.max(np.linalg.norm(clearance.tool_model(arm.gripper()),axis=1)))
                envelope=2*radius*np.sin((total_turn+np.radians(2))/2)
                chosen=(goal,axis); report.update(selected=item,rotation_envelope_m=envelope)
                break
        if chosen is None: raise RuntimeError('No valid level-finger cap approach through the public API')
        goal,axis=chosen
        report['target']={'ee_target_m':goal.tolist(),'jaw_point_m':jaw.tolist()}
        report['path']=clearance.check_path(arm,[goal],margin_m=.02+report['rotation_envelope_m'],camera='side',final_ignore=['culture_flask','flask_cap'],allow_table_contact=True)
        if not report['path']['ok']: raise RuntimeError('Swept path with rotation envelope refused')
        if args.execute:
            if np.max(np.abs(arm.q()-start))>.0015: raise RuntimeError('Arm changed during planning')
            dispatched=True
            with arm.tabletop_contact('descend') as guard:
                report['motion']=arm.move_to(goal,tool_axis=axis,tolerance_m=.004,passes=1)
            if not report['motion']['within_tolerance'] or report['motion']['tool_axis_error_deg']>2: raise RuntimeError('Pregrasp endpoint not reached')
    except Exception as exc:
        report['error']=str(exc); raise
    finally:
        if guard is not None: report['contact_load']=guard.report()
        if dispatched: target_motion.finish(observation,'side',up,'descent' if 'error' not in report else 'descent_failed',report)
        report['after']=arm.state(); path.write_text(json.dumps(report,indent=2)+'\n'); print(json.dumps({'report':str(path),**report},indent=2))


if __name__=='__main__': main()
