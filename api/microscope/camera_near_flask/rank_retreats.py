"""Rank empty retreat hypotheses against a saved reviewed cloud, 2026-10-18.

This reuses one measured cloud for read-only comparison, never motion authority.
Fresh public preflight is still required for the chosen candidate.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation
p=argparse.ArgumentParser(description=__doc__)
for name in ('hub-root','candidates','output'):p.add_argument('--'+name,type=Path,required=True)
p.add_argument('--audit',type=Path,required=True,nargs='+')
p.add_argument('--arm',required=True);a=p.parse_args();sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub import clearance,motion
from hub.motion import Arm
from validate_pose import nominal_commands,_pose,sweep_distances
arm=Arm(a.arm);before=arm.q()
cloud=np.concatenate([np.load(json.loads(path.read_text())['audit']['evidence']['arrays_path'])['cloud'] for path in a.audit])
fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
out=[]
try:
    rows=json.loads(a.candidates.read_text())
    if isinstance(rows,dict): rows=rows['candidates']
    for index,row in enumerate(rows):
        plan=row.get('hover_plan',row.get('plan'));q,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],motion.MAX_SEGMENT_RAD,motion.DEADBAND_RAD)
        poses=[_pose(arm,x) for x in q]
        distances,_,_=sweep_distances(clearance.tool_model(plan['opening_ratio']),np.array([x[0] for x in poses]),np.array([x[1]@fixed@mount for x in poses]),cloud)
        out.append(dict(index=row.get('candidate_index',index),start=float(distances[0]),end=float(distances[-1]),minimum=float(distances.min()),distance_samples=distances[::max(1,len(distances)//15)].tolist()))
finally:arm.ik.update_configuration(before)
a.output.write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
