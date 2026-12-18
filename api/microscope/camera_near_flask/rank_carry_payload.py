"""Read-only candidate payload sweeps against an observed cloud, 2026-10-18.

Subsampled nominal poses use their maximum vertex displacement as conservative
sampling allowance. Final candidate still requires fresh full native checks.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
for k in ('hub-root','candidates','payload','output'):p.add_argument('--'+k,type=Path,required=True)
p.add_argument('--limit',type=int,default=16);a=p.parse_args();sys.path.insert(0,str(a.hub_root))
for k in ('see/molmo_er_grasp','carry/flask_cycles'):sys.path.insert(0,str(Path(__file__).parents[2]/k))
from hub.motion import Arm,MAX_SEGMENT_RAD,DEADBAND_RAD
from validate_pose import _pose,nominal_commands
from translate import audit_payload_cloud
arm=Arm('arm1');data=np.load(a.payload);so,sr=_pose(arm,data['q'][0]);local=(data['payload_world'][0]-so)@sr
rows=json.loads(a.candidates.read_text())['candidates'];results=[]
for i,row in enumerate(rows[:a.limit]):
 plan=row['plan'];qs,_,_=nominal_commands(plan['start_q'],plan['predicted_q'],plan['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
 indices=sorted(set(range(0,len(qs),10))|{len(qs)-1});poses=[_pose(arm,qs[j]) for j in indices]
 origins=np.array([o for o,r in poses]);workspace_ok=bool(np.all(origins>=arm.wmin) and np.all(origins<=arm.wmax))
 audit=audit_payload_cloud(local,data['cloud'],np.array([r for o,r in poses]),np.array([o for o,r in poses]),.02)
 gap=float(min(audit['distances']));result=dict(index=i,minimum_gap_m=gap,required_margin_m=audit['required_margin_m'],workspace_ok=workspace_ok,flange_max_m=origins.max(0).tolist(),ok=bool(gap>=audit['required_margin_m'] and workspace_ok),delta_m=row['delta_m'],tool_axis=row['tool_axis'])
 results.append(result);print(json.dumps(result),flush=True)
a.output.write_text(json.dumps(results,indent=2)+'\n')
