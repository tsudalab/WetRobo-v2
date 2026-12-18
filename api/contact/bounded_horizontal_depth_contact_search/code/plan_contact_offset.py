"""Generate a bounded horizontal depth-search offset from runtime camera axes.

First trial 2026-10-18. Positive distance searches farther from the camera at
constant physical height. This is an experimental candidate, not a measured
target-depth correction. Execute only after a reviewed clear retreat and native
path/load checks, then inspect the unchanged camera image again.
"""
import argparse,json,sys
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root',type=Path,required=True)
p.add_argument('--arm',required=True);p.add_argument('--camera',required=True)
p.add_argument('--distance-m',type=float,required=True)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub import vision
from hub.motion import Arm
arm=Arm(a.arm)
if not .01<=abs(a.distance_m)<=.03:raise ValueError('Search offset must be10--30mm')
up=np.asarray(arm.profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
basis=vision.to_robot(a.camera,np.array([[0.,0.,0.],[0.,0.,1.]]))
forward=basis[1]-basis[0]
horizontal=forward-up*(forward@up)
horizontal/=np.linalg.norm(horizontal)
delta=horizontal*a.distance_m
record=dict(before=arm.state(),tool_axis=arm.tool_axis().tolist(),delta_m=delta.tolist(),
            step_distance_m=a.distance_m,vertical_component_m=float(delta@up),
            estimated_camera_depth_change_m=float(delta@forward),
            interpretation='Bounded search hypothesis; surface identity and physical contact remain unverified.',hardware_motion=False)
a.output.write_text(json.dumps(record,indent=2)+'\n');print(json.dumps(record))
