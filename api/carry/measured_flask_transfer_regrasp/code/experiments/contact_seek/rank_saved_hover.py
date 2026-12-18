"""Rank archived fixed-roll hover solutions, checked 2026-10-12.

Reads saved candidates and runtime MJCF limits only; no RPC, IK search or motion.
Margins cover saved start/solver/nominal endpoint, not an unsaved swept path.
Model limits are not independently verified actuator command limits.
"""
import argparse
import json
from pathlib import Path

import mujoco
import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--report', type=Path, required=True)
    p.add_argument('--hub-root', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    report = json.loads(args.report.read_text())
    profile = json.loads((args.hub_root/'arms'/f"{report['actual_before']['arm']}.json").read_text())
    model_path = Path(profile['checkout'])/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'
    model = mujoco.MjModel.from_xml_path(str(model_path))
    ids = [mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, f'left_arm_joint{i}') for i in range(1, 7)]
    if min(ids) < 0:
        raise ValueError('Runtime model is missing expected kinematic joints')
    limits = model.jnt_range[ids].copy()
    limits[5, 0] = max(limits[5, 0], report['conservative_q6_bounds_rad'][0])
    limits[5, 1] = min(limits[5, 1], report['conservative_q6_bounds_rad'][1])
    rows = []
    for case in report['cases']:
        if case['hypothetical_relative_roll_deg'] != 0:
            continue
        for index, c in enumerate(case.get('candidates', [])):
            if not c['pose']['valid']:
                continue
            q = np.array([c['pose'][key] for key in ('start_q', 'predicted_q', 'nominal_terminal_q')])
            margins = np.minimum(q-limits[:, 0], limits[:, 1]-q).min(axis=0)
            rows.append({'index': index, 'label': c['label'],
                         'closing_tilt_deg': c['closing_axis_tilt_from_support_deg'],
                         'jaw_error_mm': 1000*c['jaw_error_m'],
                         'azimuth_alignment_deg': c['support_plane_alignment_deg'],
                         'minimum_saved_pose_joint_margin_rad': float(margins.min()),
                         'joint_margins_rad': margins.tolist(),
                         'requested_tool_axis': c['requested_tool_axis'],
                         'nominal_terminal_q': c['pose']['nominal_terminal_q']})
    rows.sort(key=lambda r: (r['closing_tilt_deg'], -r['minimum_saved_pose_joint_margin_rad'], r['jaw_error_mm']))
    eligible = [r for r in rows if r['closing_tilt_deg'] <= 5 and r['minimum_saved_pose_joint_margin_rad'] > .01]
    out = {'source_report': str(args.report), 'model': str(model_path), 'limits_rad': limits.tolist(),
           'valid_count': len(rows), 'closing_tilt_at_most_5_and_margin_above_01': eligible,
           'ranked_valid': rows,
           'limitations': ['No live state or path validation.', 'Grid label tilt is tool-axis tilt, not closing-axis tilt.',
                          'Endpoint margins do not establish descent feasibility or grasp clearance.',
                          'Q6 conservative source is the saved proposal; other limits are runtime model limits.']}
    args.output.write_text(json.dumps(out, indent=2)+'\n')
    print(json.dumps({'valid_count': len(rows), 'eligible': eligible, 'best_tilt': rows[:8]}, indent=2))


if __name__ == '__main__':
    main()
