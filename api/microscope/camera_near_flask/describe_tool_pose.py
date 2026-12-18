"""Report runtime modeled tool axes and vertical jaw span, no motion (2026-10-19)."""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--arm',required=True);p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root));from hub.motion import Arm
from hub import clearance
arm=Arm(a.arm);rotation,origin=clearance.link6_pose(arm);up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
result=dict(state=arm.state(),tool_axis=rotation[:,2].tolist(),closing_axis=rotation[:,1].tolist(),closing_axis_tilt_deg=float(np.degrees(np.arcsin(abs(rotation[:,1]@up)))),jaw_m=(origin+rotation@np.array(arm.profile['tool']['jaw_point_link6_m'])).tolist(),model_only=True,motion_commanded=False)
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
