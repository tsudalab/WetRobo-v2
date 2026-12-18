"""Measure reviewed RGB points through the accepted camera reference.

Created 2026-10-19. Depth surface identity must be reviewed; transparent body
depth is not assumed to be the bottle. This read-only tool never moves an arm.
"""
import argparse
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root', type=Path, required=True)
p.add_argument('--camera', required=True)
p.add_argument('--points', type=Path, required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
sys.path.insert(0, str(a.hub_root))
from hub import vision
f = vision.snapshot(a.camera)
if f.age_s > 1:
    raise RuntimeError('Stale frame')
a.output.mkdir(parents=True, exist_ok=False)
Image.fromarray(f.rgb).save(a.output / 'raw.png')
selections = {}
for name, uv in json.loads(a.points.read_text()).items():
    u, v = np.array(uv) * [f.rgb.shape[1]-1, f.rgb.shape[0]-1]
    row = vision.point_at(f, float(u), float(v))
    if row['point_m'] is not None:
        row['point_robot_m'] = vision.to_robot(a.camera, np.array([row['point_m']]))[0].tolist()
    selections[name] = row
report = dict(camera=a.camera, frame_s=f.unix_s, selections=selections,
              interpretation='Observed depth surfaces; object correspondence needs image review', motion_commanded=False)
(a.output / 'report.json').write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps(report, indent=2))
