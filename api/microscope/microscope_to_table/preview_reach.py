"""Read-only public-API grasp-pose search; first checked 2026-10-16.

Uses a saved RGB-D hypothesis to diagnose reach before any physical approach.
Finite sampled directions and one measured IK start cannot prove global
unreachability. No lease, actuator commands, collision waiver, or target-depth
certification. Existing audited public move_to predictor is reused unchanged.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.spatial.transform import Rotation


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--observation',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--targets',nargs='+',default=['target_cap','target_body'])
    p.add_argument('--axis-samples',type=int,default=128)
    p.add_argument('--side-only',action='store_true',help='Sample horizontal approach axes and +/-10 degree tilts; hypothesis envelope only')
    p.add_argument('--configured-home-preview',action='store_true',help='Read-only hypothetical start from runtime home, keeping undriven measured joints; requires fresh replan after actual handover')
    a = p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'see/molmo_er_grasp'))
    from hub.motion import Arm
    from validate_pose import plan_pose
    from hub import clearance
    arm = Arm(a.arm)
    q = arm.q().copy()
    before = arm.state()
    pose = getattr(arm.rpc,f'get_{arm.side}_ee_pose')()
    if a.configured_home_preview:
        for joint in arm.profile['driven_joints']:
            q[joint]=arm.profile['home_q_rad'][joint]
        arm.ik.update_configuration(q)
        pose=arm.ik.forward_kinematics()
    ratio = arm.gripper()
    gains = {(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
    class ReadOnlyRPC:
        def __getattr__(self,name):
            if name == f'get_{arm.side}_ee_pose':
                return lambda:pose
            raise RuntimeError('Frozen adapter forbids '+name)
    arm.rpc = ReadOnlyRPC()
    arm.q = lambda:q.copy()
    arm.gripper = lambda:ratio
    arm._gain = lambda i,s:gains[i,s]
    up = np.array(arm.profile['frame']['vertical_m'],float)
    up /= np.linalg.norm(up)
    offset = np.array(arm.profile['tool']['jaw_point_link6_m'],float)
    if np.linalg.norm(offset[:2])>1e-9:
        raise RuntimeError('This preview requires an axial jaw offset')
    axes = [-up]
    if a.side_only:
        seed=np.eye(3)[np.argmin(abs(up))]
        tangent=seed-up*(seed@up);tangent/=np.linalg.norm(tangent)
        other=np.cross(up,tangent)
        axes=[]
        for tilt in (-10,0,10):
            for angle in np.linspace(0,2*np.pi,a.axis_samples,endpoint=False):
                axes.append(np.cos(np.radians(tilt))*(np.cos(angle)*tangent+np.sin(angle)*other)+np.sin(np.radians(tilt))*up)
    else:
        for i in range(a.axis_samples):
            z = 1-2*(i+.5)/a.axis_samples
            azimuth = i*np.pi*(3-np.sqrt(5))
            axes.append(np.array([np.sqrt(1-z*z)*np.cos(azimuth),np.sqrt(1-z*z)*np.sin(azimuth),z]))
    observed = json.loads(a.observation.read_text())
    camera_rotation=None
    if observed.get('calibration',{}).get('T_robot_camera'):
        camera_rotation=np.asarray(observed['calibration']['T_robot_camera'])[:3,:3]
    report = dict(before=before,created_s=time.time(),observation=str(a.observation),
        motion_commanded=False,depth_identity='unverified',candidates=[],outside_workspace=0,
        configured_home_hypothesis=a.configured_home_preview,side_approach_search=a.side_only,
        limitations='No motion authority; transparent target depth unverified. Configured home is a preview, not live start.')
    fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    for name in a.targets:
        target = np.array(observed['selections'][name]['point_robot_m'])
        for axis in axes:
            goal = target-offset[2]*axis
            if np.any(goal<arm.wmin) or np.any(goal>arm.wmax):
                report['outside_workspace']+=1
                continue
            plan = plan_pose(arm,goal,axis)
            arm.ik.update_configuration(plan['nominal_terminal_q'])
            rotation=np.asarray(arm.ik.forward_kinematics().rotation().as_matrix())@fixed@mount
            closing_tilt=float(np.degrees(np.arcsin(np.clip(abs(rotation[:,1]@up),0,1))))
            arm.ik.update_configuration(q)
            report['candidates'].append(dict(target=name,axis=axis.tolist(),
                tool_axis_camera_z=None if camera_rotation is None else float((axis@camera_rotation)[2]),
                axis_vertical_component=float(axis@up),closing_axis_tilt_deg=closing_tilt,plan=plan))
    ranked=sorted(report['candidates'],key=lambda x:(not x['plan']['valid'],x['closing_axis_tilt_deg'],x['plan']['residuals']['nominal_terminal']['position_to_goal_m']))
    report['valid_count']=sum(x['plan']['valid'] for x in ranked)
    report['summary']=[dict(target=x['target'],axis=x['axis'],vertical=x['axis_vertical_component'],
        closing_axis_tilt_deg=x['closing_axis_tilt_deg'],
        reasons=x['plan']['reasons'],residuals=x['plan']['residuals']['nominal_terminal']) for x in ranked[:5]]
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({k:v for k,v in report.items() if k!='candidates'},indent=2))


if __name__=='__main__':
    main()
