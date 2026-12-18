"""Preserve last reviewed full payload hull through occlusion, 2026-10-18.

Re-express an audited initial world hull in its measured flange frame. No
clipping, calibration correction, or motion. Additional padding belongs to the
carry command; attachment/occlusion evidence must be reviewed separately.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','archive','source','output'):p.add_argument('--'+k,type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
from validate_pose import _pose
s=json.loads((a.source/'report.json').read_text());arm=Arm(s['after']['arm']);d=np.load(a.archive);o,r=_pose(arm,d['q'][0]);v=(d['payload_world'][0]-o)@r
record=dict(source_observation=str(a.source),archive=str(a.archive),vertices_flange_local_m=v.tolist(),
 evidence='Unclipped archived full-object hull from last reviewed visible pose; subsequent occlusion is not a reason to shrink it.',
 limitation='Rigid attachment remains hypothesis; inspect current cap/jaws and preserve uncertainty padding.')
a.output.write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(dict(vertices=len(v),motion_commanded=False)))
