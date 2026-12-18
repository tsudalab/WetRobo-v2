"""Evaluate frozen deterministic lift policy against four operator-reviewed clips.

Created 2026-10-13. Labels are evaluation-only and never passed to the verifier.
This is a small retrospective engineering check, not a generalization benchmark.
"""
import json
from pathlib import Path
from verify_lift import verify


CASES = [
    ('outbound_lift', 'run01/localize_point', 'run01/lift_video', 'retreat-1791868070170666740', True),
    ('destination_regrasp', 'run01/destination_instance', 'run01/regrasp_lift_video', 'retreat-1791868755392531137', True),
    ('empty_return_regrasp', 'run02/destination_point', 'run02/regrasp_lift_video', 'retreat-1791869593734817373', False),
    ('recovery_lift', 'run02/recovery_target', 'run02/recovery_lift_video', 'retreat-1791870763319809316', True),
]


def main():
    folder = Path(__file__).resolve().parent
    root = folder.parent
    reports = []
    for name, source, recording, action, label in CASES:
        source = root/source
        report = verify(source/'frame_1.npz', source/'observation.json', root/recording,
                        source/action/'report.json')
        (folder/f'{name}.json').write_text(json.dumps(report, indent=2)+'\n')
        reports.append({'case': name, 'reviewed_actual_lift': label,
            'status': report['status'], 'observed_lift': report['observed_lift'],
            'reasons': report.get('reasons'), 'features': [report['source_feature_count'],
                report.get('initial_visible_features'), report.get('final_visible_features')],
            'report': str(folder/f'{name}.json')})
    summary = {'policy_changed_using_these_labels': False, 'cases': reports,
        'known_decisions': sum(r['observed_lift'] is not None for r in reports),
        'correct_known_decisions': sum(r['observed_lift'] == r['reviewed_actual_lift'] for r in reports),
        'unknown': sum(r['observed_lift'] is None for r in reports),
        'limitations': 'Four same-bench retrospective clips; no prospective live or cross-lab validation.'}
    (folder/'evaluation.json').write_text(json.dumps(summary, indent=2)+'\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
