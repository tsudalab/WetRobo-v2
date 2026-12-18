"""Read-only paired grasp/stack reach hypotheses, first reviewed 2026-10-17.

Select fresh source-bottom and destination-top body centres as raw normalized
pixels. Intersect their rays with separately measured support hypotheses, then
translate the cap goal by the body-centre displacement. This assumes unchanged
flask attitude; estimate actual attitude change from both predicted tool frames.
No lease, motion, calibration edits, collision waiver, or support certification.
"""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--destination',type=Path,required=True)
    p.add_argument('--source-centre',nargs=2,type=float,required=True)
    p.add_argument('--destination-centre',nargs=2,type=float,required=True)
    p.add_argument('--samples',type=int,default=256)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'molmo_er_grasp'))
    from hub.motion import Arm
    from hub import vision
    from validate_pose import plan_pose
    source=json.loads(a.source.read_text());destination=json.loads(a.destination.read_text())
    def intersect(report,uv,offset):
        obs=Path(report['observation']);data=np.load(obs/'frame.npz')
        fx,fy,cx,cy=data['intrinsics'];h,w=data['rgb'].shape[:2]
        ray=np.array([(uv[0]*(w-1)-cx)/fx,(uv[1]*(h-1)-cy)/fy,1.])
        normal=np.array(report['camera_normal_from_registered_vertical'])
        point=ray*(offset/(normal@ray))
        camera=json.loads((obs/'report.json').read_text())['camera']
        return vision.to_robot(camera,point[None])[0]
    sbody=intersect(source,a.source_centre,source['pooled_offset_median_m'])
    dheight=destination['selections']['body_front_hypothesis']['body_height_m']
    dbody=intersect(destination,a.destination_centre,destination['pooled_offset_median_m']+dheight)
    scap=np.array(source['selections']['body_front_hypothesis']['point_robot_m'])
    dcap=scap+dbody-sbody
    arm=Arm(a.arm);q=arm.q().copy();state=arm.state()
    pose=getattr(arm.rpc,f'get_{arm.side}_ee_pose')()
    ratio=arm.gripper();gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
    class FrozenRPC:
        def __getattr__(self,name):
            if name==f'get_{arm.side}_ee_pose':return lambda:pose
            raise RuntimeError('Read-only adapter refuses '+name)
    arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda i,s:gains[i,s]
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=arm.profile['tool']['jaw_point_link6_m'];assert np.linalg.norm(offset[:2])<1e-9
    candidates=[]
    for i in range(a.samples):
        z=1-2*(i+.5)/a.samples;t=i*np.pi*(3-np.sqrt(5))
        axis=np.array([np.sqrt(1-z*z)*np.cos(t),np.sqrt(1-z*z)*np.sin(t),z])
        goals=[point-axis*offset[2] for point in (scap,dcap)]
        if np.any(goals[0]<arm.wmin) or np.any(goals[0]>arm.wmax):continue
        sp=plan_pose(arm,goals[0],axis)
        if not sp['valid']:continue
        arm.ik.update_configuration(sp['nominal_terminal_q']);sr=arm.ik.forward_kinematics().rotation().as_matrix()
        # Destination IK starts from the predicted source, never a replayed joint command.
        original_q=q.copy();original_pose=pose
        q=np.array(sp['nominal_terminal_q']);pose=arm.ik.forward_kinematics()
        dp=plan_pose(arm,goals[1],axis)
        arm.ik.update_configuration(dp['nominal_terminal_q']);dr=arm.ik.forward_kinematics().rotation().as_matrix()
        q=original_q;pose=original_pose;arm.ik.update_configuration(q)
        tilt=float(np.degrees(np.arccos(np.clip(up@(dr@sr.T@up),-1,1))))
        candidates.append(dict(axis=axis.tolist(),source_plan=sp,destination_plan=dp,carried_plane_tilt_deg=tilt))
    report=dict(created_s=time.time(),before=state,motion_commanded=False,
        source_centre_robot_m=sbody.tolist(),destination_centre_robot_m=dbody.tolist(),
        source_cap_robot_m=scap.tolist(),destination_cap_robot_m=dcap.tolist(),
        source_centre_raw_norm=a.source_centre,destination_centre_raw_norm=a.destination_centre,
        source=str(a.source),destination=str(a.destination),candidates=candidates,
        limitation='Cap-height and selected support-centre hypotheses; no obstacle/payload/footprint certification.')
    a.output.write_text(json.dumps(report,indent=2)+'\n')
    ranked=sorted(enumerate(candidates),key=lambda x:(not x[1]['destination_plan']['valid'],x[1]['carried_plane_tilt_deg']))
    print(json.dumps({k:v for k,v in report.items() if k!='candidates'},indent=2))
    print(json.dumps([dict(index=i,axis=c['axis'],destination_valid=c['destination_plan']['valid'],tilt=c['carried_plane_tilt_deg'],reasons=c['destination_plan']['reasons']) for i,c in ranked[:12]],indent=2))


if __name__=='__main__':main()
