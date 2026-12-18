"""Project the last refused path's obstacle into the live camera, 2026-10-10.

Read-only diagnosis distinguishes a table obstacle from the gripper's own depth.
The current accepted hub calibration is required; no transform is substituted.
"""
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import vision

root = Path(__file__).parent
reports = sorted(root.glob('descent-*.json'))
record = next(json.loads(p.read_text()) for p in reversed(reports) if not json.loads(p.read_text())['path']['ok'])
point = np.asarray(record['path']['segments'][-1]['closest_obstacle_m'])
frame = vision.snapshot('side')
vision.to_robot('side', np.zeros((1, 3)))  # enforce accepted calibration
transform = np.asarray(json.loads((vision.CALIBRATION / 'side.json').read_text())['T_robot_camera'])
camera = (point - transform[:3, 3]) @ transform[:3, :3]
uv = [float(camera[0] / camera[2] * frame.fx + frame.cx), float(camera[1] / camera[2] * frame.fy + frame.cy)]
result = {'obstacle_robot_m': point.tolist(), 'pixel_uv': uv, 'camera_point_m': camera.tolist(), 'interpretation': 'Inspect the corresponding raw analysis-frame pixel before assigning an object identity.'}
(root / 'refusal_projection.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result, indent=2))
