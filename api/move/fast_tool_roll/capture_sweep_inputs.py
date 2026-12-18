"""Save actual geometric-audit inputs before distance work; no motion, 2026-10-22."""
import argparse
import json
from pathlib import Path
import sys
import numpy as np

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--candidate',type=Path,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--arm',required=True)
p.add_argument('--camera',required=True)
a=p.parse_args()
sys.path.insert(0,str(a.hub_root))
sys.path.insert(0,str(Path(__file__).parents[2]/'see/molmo_er_grasp'))
from hub.motion import Arm
import validate_pose
arm=Arm(a.arm)
candidate=json.loads(a.candidate.read_text())
plan=validate_pose.plan_pose(arm,candidate['plan']['goal'],candidate['tool_axis'],solver='position_axis')
class InputsSaved(Exception):pass
def save(local,origins,rotations,cloud):
    np.savez_compressed(a.output,local=local,origins=origins,rotations=rotations,cloud=cloud)
    print(json.dumps(dict(file=str(a.output),vertices=len(local),poses=len(origins),cloud=len(cloud),hardware_motion=False)))
    raise InputsSaved()
validate_pose.sweep_distances=save
try:validate_pose.audit_sweep(arm,plan,a.camera,False,[],a.output.parent/'unused')
except InputsSaved:pass
