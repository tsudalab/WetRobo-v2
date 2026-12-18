"""Derive a cap-axis grasp hypothesis from a reviewed visible top-center depth.

2026-10-20: top-center identity and pad depth are reviewed inputs, not measured
cap geometry certification. Uses runtime vertical; never moves or recalibrates.
"""
import argparse, json
from pathlib import Path
import numpy as np

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root', type=Path, required=True)
p.add_argument('--arm', required=True)
p.add_argument('--measurement', type=Path, required=True)
p.add_argument('--pad-below-top-m', type=float, required=True)
p.add_argument('--review', required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
if not 0 <= a.pad_below_top_m <= .02:
    raise ValueError('Pad-depth hypothesis must be within 0--20 mm of top')
profile = json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
up = np.asarray(profile['frame']['vertical_m'], dtype=float)
up /= np.linalg.norm(up)
data = json.loads(a.measurement.read_text())
if data.get('kind') == 'reviewed_multiview_point_hypothesis':
    if not data.get('usable_candidate'):
        raise ValueError('Multiview correspondence did not pass its consistency check')
    if data.get('coarse_hover_only') and a.pad_below_top_m:
        raise ValueError('Coarse correspondence cannot define a seated cap grasp')
    data = dict(selections={'cap_top': {'point_robot_m': data['point_robot_m']}},
                frame_s=min(v['frame_s'] for v in data['views']),
                multiview_source=data)
top = np.asarray(data['selections']['cap_top']['point_robot_m'], dtype=float)
target = top - a.pad_below_top_m * up
data['selections']['cap'] = dict(point_robot_m=target.tolist())
data['hypothesis'] = dict(source=str(a.measurement), top_center_robot_m=top.tolist(),
    pad_below_top_m=a.pad_below_top_m, review=a.review,
    limitation='Top-center depth and chosen pad depth need actual per-finger verification')
a.output.write_text(json.dumps(data, indent=2)+'\n')
print(json.dumps(data['hypothesis'], indent=2))
