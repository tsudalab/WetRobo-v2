"""Reconstruct the recorded rejected lift; no robot connection or motion, 2026-10-10.

Uses saved joint measurements solely for model orientation, the saved flange
start/goal and rejected obstacle. Original depth cloud was not retained. Uses
current installed model/calibration, clearly labelled as a reconstruction.
"""
from pathlib import Path
import json
import sys
import numpy as np
from PIL import Image
from scipy.spatial.transform import Rotation

ROOT = Path('/home/user/src/google/wetrobo-hub')
sys.path.insert(0, str(ROOT))
from hub import clearance, registry, refusal_video

source = Path(__file__).parents[1] / 'flask_grasp/lift-1791605125435068593.json'
saved = json.loads(source.read_text())
profile = next(a for a in registry.arms() if a['name'] == 'arm1')
sys.path.insert(0, profile['checkout'])
from robot.arm.ik_solver import SingleArmIK
ik = SingleArmIK(str(Path(profile['checkout']) / 'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),
                 joint_names=[f'left_arm_joint{i}' for i in range(1, 7)], ee_frame='left_arm_ee')
ik.init(np.asarray(saved['before']['q_rad']))
rotation = ik.forward_kinematics().rotation().as_matrix() @ Rotation.from_euler('xyz', clearance.SITE_IN_LINK6).as_matrix().T
rotation = rotation @ Rotation.from_euler('z', profile['tool'].get('mount_rotation_deg', 0), degrees=True).as_matrix()
created = int(source.stem.split('-')[-1]) / 1e9
bundle = {'retrospective': True, 'source_report': str(source), 'original_cloud_available': False,
          'model': clearance.tool_model() @ rotation.T,
          'cloud': np.asarray([saved['path']['segments'][-1]['closest_obstacle_m']]),
          'start': np.asarray(saved['before']['ee_xyz_m']), 'waypoints': np.asarray([saved['goal_m']]),
          'up': profile['frame']['vertical_m'], 'result': saved['path'],
          'source_unix_s': created,
          'reconstruction_note': 'Current installed model and calibration; only recorded obstacle retained. Adjacent archived image is contextual, not the original collision snapshot.'}
photos = list((ROOT / 'state/analysis/labowner').glob('*look-side.jpg'))
if photos:
    photo = min(photos, key=lambda p: abs(p.stat().st_mtime-created))
    if abs(photo.stat().st_mtime-created) < 120:
        bundle['rgb'] = np.asarray(Image.open(photo).convert('RGB'))
        bundle['context_photo'] = str(photo)
        bundle['context_photo_offset_s'] = photo.stat().st_mtime-created
        bundle['transform'] = json.loads((ROOT/'registry/calibration/side.json').read_text())['T_robot_camera']
        intr = json.loads((ROOT/'state/frames/side.json').read_text())['intrinsics']
        bundle['intrinsics'] = [intr[k] for k in ('fx', 'fy', 'cx', 'cy')]
result = refusal_video.save(bundle, ROOT/'state/analysis', 'labowner', registry.MONITOR_URL,
                           stem='20261010-recorded-lift-refusal-reconstruction')
Path(__file__).with_name('published.json').write_text(json.dumps(result, indent=2)+'\n')
print(json.dumps(result, indent=2))
