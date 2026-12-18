"""Derive a sign-equivalent jaw roll from measured directions, offline only.

Last checked 2026-10-12 against synthetic rigid rotations. Flask image directions
remain hypotheses; this calculation supplies no hardware capability or clearance.
No arm imports, actuator commands, registry mutations or camera access occur here.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np


def _unit(value):
    vector = np.asarray(value, dtype=float)
    if vector.shape != (3,) or not np.isfinite(vector).all() or np.linalg.norm(vector) < 1e-9:
        raise ValueError('Expected a finite nonzero three-vector')
    return vector / np.linalg.norm(vector)


def closing_roll_candidates(current_closing, tool_axis, desired_closing):
    """Right-hand tool-z angles, treating opposite parallel-jaw axes equally.

    A roll cannot remove a component parallel to the tool axis. Report the best
    possible angular residual explicitly instead of pretending the projection
    achieves the supplied direction exactly.
    """
    axis, current, desired = map(_unit, (tool_axis, current_closing, desired_closing))
    if abs(float(current @ axis)) > 1e-4:
        raise ValueError('Measured closing and tool axes must be perpendicular')
    component = float(desired @ axis)
    planar = desired - component * axis
    if np.linalg.norm(planar) < 1e-8:
        raise ValueError('Desired direction is parallel to tool axis; roll is undefined')
    planar = _unit(planar)
    signed = float(np.degrees(np.arctan2(axis @ np.cross(current, planar), current @ planar)))
    opposite = (signed + 360) % 360 - 180
    angles = sorted((signed, opposite), key=lambda a: (abs(a), a))
    return {
        'angle_candidates_deg': angles,
        'minimum_direction_residual_deg': float(np.degrees(np.arcsin(np.clip(abs(component), 0, 1)))),
        'projected_desired_closing_robot': planar.tolist(),
        'semantics': 'Positive right-hand rotation about current mounted tool z; parallel-jaw sign is interchangeable.',
        'hardware_motion': False,
        'limits_checked': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--orientation-report', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    source = json.loads(args.orientation_report.read_text())
    reports = []
    for state in source['states']:
        result = closing_roll_candidates(state['closing_axis_robot'], state['tool_axis_robot'], source['closing_direction_robot'])
        reports.append({'state': state['state'], **result})
    args.out.write_text(json.dumps({
        'source': str(args.orientation_report), 'states': reports,
        'limitations': source['limitations'] + ['Angles do not establish actuator availability, joint limits, or rotational clearance.'],
        'hardware_motion': False,
    }, indent=2) + '\n')


if __name__ == '__main__':
    main()
