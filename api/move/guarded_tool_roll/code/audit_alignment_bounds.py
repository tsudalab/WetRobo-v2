"""Read-only compare saved hover candidates against URDF/MJCF joint bounds.

Last checked 2026-10-12. Source paths are the recorded runtime provenance audit;
no robot connection, lease, controller construction, or hardware calls. Every
nominal first-pass command is checked, but actual tracking remains unverified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--scan', type=Path, required=True)
    p.add_argument('--source-audit', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--hub-root', type=Path, required=True)
    args = p.parse_args()
    source = json.loads(args.source_audit.read_text())
    paths = [Path(source[k]['path']) for k in ('driver_urdf', 'hub_ik_mjcf')]
    roots = [ET.parse(path).getroot() for path in paths]
    urdf = np.asarray([[float(roots[0].find(f"joint[@name='joint{i}']/limit").get(k)) for k in ('lower', 'upper')] for i in range(1,7)])
    mjcf = np.asarray([[float(v) for v in roots[1].find(f".//joint[@name='left_arm_joint{i}']").get('range').split()] for i in range(1,7)])
    bounds = np.column_stack([np.maximum(urdf[:,0],mjcf[:,0]),np.minimum(urdf[:,1],mjcf[:,1])])
    scan = json.loads(args.scan.read_text())
    report = {'source_scan': str(args.scan), 'sources': [{'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in paths],
              'urdf_limits_rad':urdf.tolist(),'mjcf_limits_rad':mjcf.tolist(),'intersection_limits_rad':bounds.tolist(),
              'hardware_calls':False,'actual_controller_bounds_read':False,'cases':[]}
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from validate_pose import nominal_commands
    sys.path.insert(0,str(args.hub_root))
    from hub.motion import MAX_SEGMENT_RAD, DEADBAND_RAD
    for case in scan['cases']:
        if 'candidates' not in case: continue
        rows = []
        for i in case['ranked_indices']:
            c = case['candidates'][i]; pose = c['pose']
            if not pose['valid']: continue
            commands, _, _ = nominal_commands(pose['start_q'],pose['predicted_q'],pose['duration_s_per_segment'],MAX_SEGMENT_RAD,DEADBAND_RAD)
            margin = np.minimum(commands.min(axis=0)-bounds[:,0], bounds[:,1]-commands.max(axis=0))
            rows.append({'index':i,'label':c['label'],'tool_axis':c['requested_tool_axis'],
                         'all_nominal_commands_in_intersection':bool(np.all(margin>=-1e-8)),
                         'minimum_margin_each_joint_rad':margin.tolist(),
                         **{k:c[k] for k in ('support_plane_alignment_deg','full_3d_alignment_deg','closing_axis_tilt_from_support_deg','jaw_error_m')},
                         'public_goal_m':pose['goal'], 'nominal_terminal_q':pose['nominal_terminal_q']})
        report['cases'].append({'hypothetical_relative_roll_deg':case['hypothetical_relative_roll_deg'], 'ranked_valid':rows})
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'bounds':bounds.tolist(),'cases':[{'roll':c['hypothetical_relative_roll_deg'],'top':c['ranked_valid'][:2]} for c in report['cases']]},indent=2))


if __name__ == '__main__': main()
