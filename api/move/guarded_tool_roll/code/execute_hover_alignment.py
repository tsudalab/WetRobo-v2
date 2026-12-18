"""Replan a tool-axis hover adjustment from measured pose, checked 2026-10-12.

Uses only public move_to with one Cartesian pass. Checks hub straight path plus
the exact nominal articulated tool sweep. Keeps the current jaw point as goal,
recomputes the flange offset, and retains native torque/tracking guards. This is
empty-hand hover alignment only: no descent or gripper close is performed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--reviewed-views',type=Path,required=True)
    p.add_argument('--direction-report',type=Path,required=True)
    p.add_argument('--axis',type=float,nargs=3,required=True)
    p.add_argument('--source-audit',type=Path,default=Path(__file__).resolve().parents[1]/'run09_alignment/joint6_limit_audit.json')
    p.add_argument('--arm',default='arm1');p.add_argument('--camera',default='side')
    p.add_argument('--execute',action='store_true')
    a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from hub import clearance,identity
    from hub.motion import Arm
    from validate_pose import plan_pose,audit_sweep
    from rank_closing_alignment import alignment
    arm=Arm(a.arm)
    report={'kind':'measured_hover_pointing_alignment','motion_requested':False,'before':arm.state()}
    try:
        if a.execute and not identity.load_token(a.arm):raise RuntimeError('Lease required')
        views=json.loads(a.reviewed_views.read_text())
        frame=next(f for f in views['frames'] if f['camera']==a.camera)
        if not views['stationary'] or not 0<=time.time()-frame['frame_unix_s']<300:
            raise RuntimeError('Fresh reviewed stationary views required')
        start=arm.q().copy()
        if np.max(abs(start-np.array(views['after']['q_rad'])))>.0015:raise RuntimeError('Reviewed pose changed')
        if arm.gripper()<.45:raise RuntimeError('Expected reviewed open empty jaws')
        axis=np.array(a.axis,float);axis/=np.linalg.norm(axis)
        mounted,origin=clearance.link6_pose(arm)
        offset=np.array(arm.profile['tool']['jaw_point_link6_m'])
        if np.linalg.norm(offset[:2])>1e-8:raise RuntimeError('This planner needs axial jaw offset')
        jaw=origin+mounted@offset;goal=jaw-axis*offset[2]
        up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
        desired=np.array(json.loads(a.direction_report.read_text())['desired_closing_direction_robot'])
        report.update(jaw_goal_m=jaw.tolist(),tool_axis=axis.tolist(),flange_goal_m=goal.tolist(),
                      before_alignment=alignment(mounted[:,1],desired,up),
                      direction_source=str(a.direction_report),reviewed_views=str(a.reviewed_views))
        plan=report['pose']=plan_pose(arm,goal,axis)
        if not plan['valid']:raise RuntimeError('Public pose plan invalid: '+str(plan['reasons']))
        source=json.loads(a.source_audit.read_text())
        urdf_path=Path(source['driver_urdf']['path'])
        if source['arm_side']!=arm.side or hashlib.sha256(urdf_path.read_bytes()).hexdigest()!=source['driver_urdf']['sha256']:
            raise RuntimeError('Runtime URDF provenance changed; repeat source audit')
        root=ET.parse(urdf_path).getroot()
        urdf=np.array([[float(root.find(f"joint[@name='joint{i}']/limit").get(k)) for k in ('lower','upper')] for i in range(1,7)])
        model=np.asarray(arm.ik.model.jnt_range[arm.ik.dof_ids])
        bounds=np.column_stack([np.maximum(urdf[:,0],model[:,0]),np.minimum(urdf[:,1],model[:,1])])
        # Native nominal component-clipped interpolation remains inside endpoint bounds.
        qpoints=np.array([plan['start_q'],plan['predicted_q'],plan['nominal_terminal_q']])
        margins=np.minimum(qpoints.min(axis=0)-bounds[:,0],bounds[:,1]-qpoints.max(axis=0))
        report['joint_bounds_audit']={'intersection_rad':bounds.tolist(),'minimum_margin_rad':margins.tolist(),'source':str(a.source_audit)}
        if np.any(margins<0):raise RuntimeError('Planned pose exceeds conservative runtime joint bounds')
        report['path']=clearance.check_path(arm,[goal],camera=a.camera)
        if not report['path']['ok']:raise RuntimeError('Hub path refused before motion')
        report['sweep']=audit_sweep(arm,plan,a.camera,False,[],a.output)
        if not report['sweep']['ok']:raise RuntimeError('Articulated sweep refused before motion')
        if not 0<=time.time()-report['sweep']['frame_unix_s']<15:raise RuntimeError('Sweep scene aged out')
        if np.max(abs(arm.q()-start))>.0015:raise RuntimeError('Arm changed during planning')
        if a.execute:
            report['motion_requested']=True
            report['motion']=arm.move_to(goal,tool_axis=axis,tolerance_m=.0015,passes=1)
        mounted,origin=clearance.link6_pose(arm)
        report['after_alignment']=alignment(mounted[:,1],desired,up)
        report['jaw_drift_m']=float(np.linalg.norm(origin+mounted@offset-jaw))
    except BaseException as exc:
        report.update(error=str(exc),error_type=type(exc).__name__)
        if hasattr(exc,'report'):report['refusal_report']=exc.report
    finally:
        report['after']=arm.state()
        (a.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps({k:v for k,v in report.items() if k not in ('sweep','path','pose')}))
    if report.get('error'):raise SystemExit(1)


if __name__=='__main__':main()
