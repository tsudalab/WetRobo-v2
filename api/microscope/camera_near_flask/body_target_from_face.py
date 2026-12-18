"""Derive a body-face grasp hypothesis from reviewed support-constrained corners.

First used 2026-10-19. Assumes the same planar standing face as the source;
does not validate transparent depth, contact, or hidden body thickness.
"""
import argparse,json
from pathlib import Path
import numpy as np
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--face',type=Path,required=True);p.add_argument('--fraction',type=float,default=.5)
p.add_argument('--output',type=Path,required=True)
a=p.parse_args();face=json.loads(a.face.read_text());corners=np.array(face['corners_robot_m'])
if not 0<a.fraction<1:raise ValueError('Interior fraction required')
upper=corners[:2].mean(axis=0);lower=corners[2:].mean(axis=0);target=lower+a.fraction*(upper-lower)
result=dict(source=str(a.face),fraction_from_bottom=a.fraction,motion_commanded=False,selections={'body':dict(point_robot_m=target.tolist(),status='Support-constrained broad-face hypothesis; per-finger and depth review required')})
a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
