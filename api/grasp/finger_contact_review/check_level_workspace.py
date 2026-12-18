"""Read-only level-payload yaw/workspace feasibility, first checked 2026-10-17.

Attachment and destination are explicit ray/support hypotheses. Samples all yaw
angles while holding the original body support normal vertical. No actuation;
in-box candidates still need actual IK, full payload sweep and support review.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for key in ('hub-root','source','goal','output'):p.add_argument('--'+key,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub.motion import Arm
source=json.loads((a.source/'report.json').read_text());goal=json.loads(a.goal.read_text())
arm=Arm(source['after']['arm']);up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
relative=np.array(goal['body_source_m'])-source['after']['ee_xyz_m']
target=np.array(goal['target_body_m']);axis=np.array(source['tool_axis'])
rows=[]
for yaw in np.linspace(-np.pi,np.pi,721):
    rotation=Rotation.from_rotvec(yaw*up).as_matrix()
    flange=target-rotation@relative
    rows.append(dict(yaw_deg=float(np.degrees(yaw)),flange_m=flange.tolist(),axis=(rotation@axis).tolist(),
                     inside_workspace=bool(np.all(flange>=arm.wmin)&np.all(flange<=arm.wmax))))
report=dict(source=str(a.source),goal=str(a.goal),workspace_min=arm.wmin.tolist(),workspace_max=arm.wmax.tolist(),
            minimum_required_flange_z_m=min(r['flange_m'][2] for r in rows),inside_count=sum(r['inside_workspace'] for r in rows),
            candidates=rows,motion_commanded=False,limitation='Rigid attachment and source level-plane hypotheses; numerical envelope only, not independent metrology or IK proof.')
a.output.write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='candidates'},indent=2))
