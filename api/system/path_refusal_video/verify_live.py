"""Read-only live integration check of rejection capture, 2026-10-10.

Requests a geometric check of a 50 mm vertical retreat; takes no lease and never
dispatches it. Saves the result and verifies the arm's measured pose is unchanged.
"""
import sys
import json
from pathlib import Path
import numpy as np

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub.motion import Arm
from hub import clearance

arm = Arm('arm1', token='')
q = arm.q()
up = np.asarray(arm.profile['frame']['vertical_m'], float)
up /= np.linalg.norm(up)
goal = arm.ee() + .05 * up
result = clearance.check_path(arm, [goal], camera='side', final_ignore=['culture_flask'])
report = {'check': result, 'joint_change_rad': float(np.max(np.abs(arm.q()-q))), 'motion_commanded': False}
Path(__file__).with_name('live_verification.json').write_text(json.dumps(report, indent=2)+'\n')
print(json.dumps(report, indent=2))
