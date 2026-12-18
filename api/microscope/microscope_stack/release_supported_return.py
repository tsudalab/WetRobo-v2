"""Release after visually reviewed return to this episode's support, 2026-10-17.

Requires completed fault-free descent, matching fresh image/state and proximity
to the actual post-close/pre-lift flange and axis. Caller must see the flask on
the table; proximity alone is not support/contact certification.
"""
import argparse,json,sys,time
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','source','descent','review','output'):p.add_argument('--'+key,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'calibrate/position_calibration'))
from hub.motion import Arm
from hub import identity,leases
from settling import wait_capture
from empirical_motion import save_observation
source=json.loads((a.source/'report.json').read_text());descent=json.loads(a.descent.read_text());review=json.loads((a.review/'report.json').read_text())
name=source['after']['arm'];token=identity.load_token(name)
if not token:raise RuntimeError('Own lease required')
leases.renew(name,token);arm=Arm(name,token=token);before=arm.state()
if not descent.get('motion_commanded') or descent.get('error') or descent.get('contact_load',{}).get('fault'):raise RuntimeError('Completed fault-free descent required')
up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
if np.array(descent['delta_m'])@up>=0:raise RuntimeError('Return must be downward')
if not 0<=time.time()-review['frame_s']<120 or np.max(abs(arm.q()-review['after']['q_rad']))>.0015:raise RuntimeError('Fresh matching visual support review required')
if np.max(abs(arm.q()-descent['after']['q_rad']))>.0015:raise RuntimeError('Pose changed since descent')
distance=float(np.linalg.norm(arm.ee()-source['after']['ee_xyz_m']))
if distance>.008 or np.linalg.norm(arm.tool_axis()-source['tool_axis'])>.035:raise RuntimeError('Not near this episode supported pose')
if abs(arm.gripper()-source['after']['gripper_ratio'])>.01:raise RuntimeError('Grasp aperture changed')
a.output.mkdir(parents=True,exist_ok=False)
report=dict(before=before,source=str(a.source),descent=str(a.descent),review=str(a.review),supported_pose_distance_m=distance,
    support_evidence='Caller reviewed actual image of flask on original table; not force certified',motion_commanded=True)
path=a.output/'report.json';path.write_text(json.dumps(report,indent=2)+'\n')
try:report['result']=arm.grip(.99,duration_s=1.)
except Exception as exc:report['error']=str(exc);raise
finally:
    arm.hold();frame,gate=wait_capture(arm,source['camera'],after_s=time.time());report['after']=arm.state()
    save_observation(arm,source['camera'],a.output/'observation',a.hub_root,frame,gate,before,report['after'])
    path.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
