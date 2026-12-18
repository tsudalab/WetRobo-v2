"""Read-only public pointing search to reduce aperture-dependent fingertip rise.

Checked 2026-10-12. Measures current jaw pose and projects the measured closing
direction onto true horizontal. This preserves current azimuth, not a newly
localized flask axis. Evaluates public move_to first-pass models only; no motion,
joint commands, registry modifications or collision certification.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--arm', default='arm1')
    a = p.parse_args()
    a.output.mkdir(parents=True, exist_ok=False)
    sys.path.insert(0, str(a.hub_root))
    from hub.motion import Arm
    from hub import clearance
    arm = Arm(a.arm)
    rotation, _ = clearance.link6_pose(arm)
    up = np.array(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    closing = rotation[:, 1]
    horizontal = closing-up*(closing@up)
    horizontal /= np.linalg.norm(horizontal)
    direction = a.output/'direction.json'
    direction.write_text(json.dumps({
        'created_unix_s': time.time(), 'before': arm.state(),
        'desired_closing_direction_robot': horizontal.tolist(),
        'measured_closing_direction_robot': closing.tolist(),
        'purpose': 'Reduce tilt while preserving measured current azimuth; not a fresh flask-axis measurement',
        'motion_commanded': False,
    }, indent=2)+'\n')
    search = Path(__file__).resolve().parents[2]/'see/molmo_er_grasp/roll_api/search_hover_alignment.py'
    subprocess.run([sys.executable, str(search), '--hub-root', str(a.hub_root),
                    '--direction-report', str(direction), '--output', str(a.output/'search.json'),
                    '--arm', a.arm, '--relative-roll-deg', '0'], check=True)


if __name__ == '__main__':
    main()
