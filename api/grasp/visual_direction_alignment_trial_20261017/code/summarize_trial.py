"""Summarize one actual image-alignment trial pending human review, 2026-10-17.

Only reads saved evidence. Finger landmarks are manual estimates; a small image
angle is not a subdegree accuracy claim or evidence of a successful grasp.
"""
import argparse
import json
from pathlib import Path

import numpy as np


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,required=True)
    a=p.parse_args()
    def read(name):return json.loads((a.run/name).read_text())
    before=read('before_overlay/report.json'); after=read('after_overlay/report.json')
    motion=read('pointing_move/report.json'); obs=read('after/report.json')
    up=np.array(obs['vertical']);up/=np.linalg.norm(up)
    axis=np.array(obs['tool_axis']);axis/=np.linalg.norm(axis)
    report=dict(status='awaiting_operator_alignment_judgment',operator_approved=False,
        reusable_motion_skill_published=False,camera=obs['camera'],overhead_used=False,
        before_image_angle_difference_deg=before['projected_angle_difference_deg'],
        after_image_angle_difference_deg=after['projected_angle_difference_deg'],
        actual_axis_tilt_from_down_deg=float(np.degrees(np.arccos(np.clip(axis@(-up),-1,1)))),
        fk_jaw_drift_m=motion['jaw_drift_m'],public_api='Arm.move_to(..., tool_axis=..., passes=1)',
        motion=motion['motion'],native_path_passed=motion['path']['ok'],
        articulated_sweep_passed=motion['sweep']['ok'],after=obs['after'],
        grasp_attempted=False,profile_modified=False,
        explanation='Pure axial-roll hypothesis exceeded conservative limits in the short direction; opposite direction had a prior measured stall. A fixed-jaw pointing search found a 15-degree tilt candidate. One guarded public Cartesian pointing move executed, then fresh settled real-image landmarks were reselected.',
        limitations=['Manual pixels have several-pixel uncertainty; 0.5-degree difference is a computed value, not measurement accuracy.',
          'The old executor before_alignment/after_alignment fields compare against its supplied initial-axis diagnostic, not the visual bottom-face goal; use the two hash-bound image reports for this trial.',
          'FK jaw drift is encoder/model derived, not independently measured Cartesian displacement.',
          'User approval is required before promoting this trial into the requested reusable motion skill.'])
    approval_path=a.run/'approval.json'
    if approval_path.exists():
        approval=json.loads(approval_path.read_text())
        if approval.get('approved') is True:
            report.update(status='operator_approved_visual_alignment',operator_approved=True,
                          operator_judgment=approval)
    publication_path=a.run/'publication.json'
    if publication_path.exists():
        report['publication']=json.loads(publication_path.read_text())
        report['reusable_motion_skill_published']=True
    (a.run/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
