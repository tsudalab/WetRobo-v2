"""Create a bounded pointing hypothesis between two measured axes; 2026-10-17.

No motion or reachability claim. The caller must run tool and payload sweep
checks and inspect the real object after using a waypoint.
"""
import argparse,json
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--source',type=Path,required=True)
p.add_argument('--destination',type=Path,required=True)
p.add_argument('--fraction',type=float,required=True)
p.add_argument('--output',type=Path,required=True)
p.add_argument('--current',type=Path)
p.add_argument('--destination-lift-m',type=float,default=0)
p.add_argument('--position-fraction',type=float,default=1)
a=p.parse_args()
if not 0<=a.fraction<=1:raise ValueError('Fraction must be in [0,1]')
first=np.array(json.loads(a.source.read_text())['tool_axis'],float)
last=np.array(json.loads(a.destination.read_text())['tool_axis'],float)
axis=(1-a.fraction)*first/np.linalg.norm(first)+a.fraction*last/np.linalg.norm(last)
if not np.isfinite(axis).all() or np.linalg.norm(axis)<1e-8:raise ValueError('Undefined axis interpolation')
record=dict(tool_axis=(axis/np.linalg.norm(axis)).tolist(),source=str(a.source),destination=str(a.destination),
            fraction=a.fraction,status='Untested intermediate pointing hypothesis; no actuation')
if a.current:
    if not 0<a.position_fraction<=1 or not 0<=a.destination_lift_m<=.15:raise ValueError('Invalid waypoint bounds')
    current=json.loads(a.current.read_text());destination=json.loads(a.destination.read_text())
    up=np.asarray(current['vertical'],float);up/=np.linalg.norm(up)
    goal=np.asarray(destination['after']['ee_xyz_m'])+a.destination_lift_m*up
    delta=(goal-np.asarray(current['after']['ee_xyz_m']))*a.position_fraction
    if not .01<=np.linalg.norm(delta)<=.12:raise ValueError('Waypoint displacement must be10--120mm')
    record.update(delta_m=delta.tolist(),destination_goal_m=goal.tolist(),current=str(a.current),
                  destination_lift_m=a.destination_lift_m,position_fraction=a.position_fraction)
a.output.write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps(record))
