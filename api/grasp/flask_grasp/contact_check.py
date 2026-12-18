"""Read-only tabletop grasp clearance screen, first measured 2026-10-10.

Diagnostic pad-centre heights are not assumed flask dimensions and never command
motion. Fresh registered-camera support estimates and the current wrist determine
all targets; the hub's original margin and target-only final exclusion are used.
"""
import json
from pathlib import Path
import sys
import numpy as np

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import clearance, objects, vision
from hub.motion import Arm


def main():
    arm = Arm('arm1')
    camera = 'side'
    frame = vision.snapshot(camera)
    table = vision.table_plane(frame)
    hits = [h for h in objects.find('culture_flask', frame, table)['found'] if h['accepted']]
    if len(hits) != 1:
        raise RuntimeError('Need one unambiguous flask')
    support = vision.to_robot(camera, np.asarray([hits[0]['measurement']['table_under_mask_centre_m']]))[0]
    up = np.asarray(arm.profile['frame']['vertical_m'], float)
    up /= np.linalg.norm(up)
    report = {'state': arm.state(), 'support_m': support.tolist(), 'jaw': clearance.jaw_point(arm), 'diagnostics': []}
    for height in [.04, .03, .02]:
        target = clearance.grasp_target(arm, support + height * up)
        check = clearance.check_path(arm, [target['ee_target_m']], camera=camera, final_ignore=['culture_flask'])
        report['diagnostics'].append({'diagnostic_pad_height_m': height, 'target': target, 'check': check})
    Path(__file__).with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
