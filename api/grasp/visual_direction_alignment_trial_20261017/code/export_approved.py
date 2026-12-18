"""Export approved image-alignment evidence and replay candidate ranking offline.

Checked 2026-10-17. This replay verifies software selection against a saved real
trial, not hardware reproducibility; no robot or controller is constructed.
"""
import argparse
import json
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',type=Path,required=True)
    p.add_argument('--skill',type=Path,required=True)
    a=p.parse_args()
    sys.path.insert(0,str(a.skill/'scripts'))
    from direction_alignment import choose_pointing_candidate
    def read(name):return json.loads((a.run/name).read_text())
    summary=read('summary.json')
    if summary['operator_approved'] is not True:raise RuntimeError('Actual operator judgment required')
    search=read('pointing_search/roll_hypothesis.json');obs=read('before/report.json')
    spec=dict(down_axis=[-v for v in obs['vertical']],max_tilt_deg=30,
              max_jaw_drift_m=.002,tolerance_deg=3,candidates=[])
    for c in search['pointing_candidates']:
        spec['candidates'].append(dict(id=f"tilt-{c['tilt_deg']}-azimuth-{c['azimuth_deg']}",
            tool_axis=c['axis'],predicted_image_error_deg=c['predicted_difference_deg'],
            jaw_drift_m=c['jaw_error_m'],pose_prediction_ok=c['pose']['valid'],
            joint_limits_ok=True)) # The recorded search filtered all three command states.
    ranked=choose_pointing_candidate(**spec)
    executed=read('pointing_move/report.json')['tool_axis']
    if max(abs(x-y) for x,y in zip(ranked['selected']['tool_axis'],executed))>1e-8:
        raise RuntimeError('Reusable ranking does not reproduce the selected actual trial')
    (a.run/'portable_ranking_input.json').write_text(json.dumps(spec,indent=2)+'\n')
    (a.run/'portable_ranking_result.json').write_text(json.dumps(ranked,indent=2)+'\n')
    evidence={k:summary[k] for k in ('status','operator_approved','operator_judgment',
        'before_image_angle_difference_deg','after_image_angle_difference_deg',
        'actual_axis_tilt_from_down_deg','fk_jaw_drift_m','native_path_passed',
        'articulated_sweep_passed','camera','overhead_used','grasp_attempted','profile_modified')}
    evidence.update(offline_ranking_reproduced_selected_candidate=True,
        before_source_sha256=read('before_overlay/report.json')['source_sha256'],
        after_source_sha256=read('after_overlay/report.json')['source_sha256'],
        operator_approval_is_not_grasp_success=True)
    (a.skill/'references/approved_trial.json').write_text(json.dumps(evidence,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(evidence,ensure_ascii=False))


if __name__=='__main__':main()
