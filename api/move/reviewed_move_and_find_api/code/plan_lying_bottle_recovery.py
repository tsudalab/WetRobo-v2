"""Measure a lying cap and preview raised/top grasp candidates, 2026-10-22.

Surface identity and radius correction are reviewed hypotheses. Uses runtime
vertical and existing Cartesian planner; no motion or successful grasp claim.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
for name in ('hub-root', 'points', 'output'):
    p.add_argument('--'+name, type=Path, required=True)
p.add_argument('--arm', required=True)
p.add_argument('--camera', required=True)
p.add_argument('--surface-key', default='cap_upper')
p.add_argument('--radius-m', type=float, required=True)
p.add_argument('--review', required=True)
p.add_argument('--lifts', type=float, nargs='+', default=[.07,.05,0.])
p.add_argument('--tilts', type=float, nargs='+', default=[90.,80.,70.])
a=p.parse_args()
if not 0<a.radius_m<.04 or not a.review.strip():
    raise ValueError('Reviewed cap radius hypothesis required')
work=Path(__file__).resolve().parents[2]
a.output.mkdir(parents=True,exist_ok=False)
subprocess.run([sys.executable,str(work/'experiments/bottle_to_front/measure_scene.py'),
    '--hub-root',str(a.hub_root),'--camera',a.camera,'--points',str(a.points),
    '--output',str(a.output/'measurement')],check=True,stdout=(a.output/'measurement.log').open('w'))
profile=json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
up=np.asarray(profile['frame']['vertical_m'],float);up/=np.linalg.norm(up)
target=json.loads((a.output/'measurement/report.json').read_text())
surface=np.asarray(target['selections'][a.surface_key]['point_robot_m'])
target['selections']['cap']={'point_robot_m':(surface-a.radius_m*up).tolist()}
target['hypothesis']={'cap_radius_m':a.radius_m,'review':a.review,'surface_key':a.surface_key}
(a.output/'target.json').write_text(json.dumps(target,indent=2)+'\n')
subprocess.run([sys.executable,str(work/'experiments/bottle_to_front/plan_grasp.py'),
    '--hub-root',str(a.hub_root),'--arm',a.arm,'--target',str(a.output/'target.json'),
    '--output',str(a.output/'plan'),'--solver','position_axis','--lifts',*map(str,a.lifts),
    '--tilts',*map(str,a.tilts),'--yaws','0'],check=True)
