"""Separate executed calibration cost from diagnosis pauses; measured 2026-10-16.

Read existing receipts only. Successful-phase sums are not uninterrupted replay
times. Startup handover is not included unless independently recorded.
"""
import argparse
import json
from pathlib import Path


def summarize(run):
    state = json.loads((run / 'workflow.json').read_text())
    collection = json.loads((run / 'samples/timing.json').read_text())
    phases = state['phases']
    active = sum(r['elapsed_s'] for r in collection['stages'])
    active += sum(r['elapsed_s'] for r in phases if r['status'] == 'completed'
                  and r['name'] not in ('collect', 'park'))
    reports = []
    for path in sorted((run / 'samples').glob('move*/report.json')) + [run / 'image_goal01/move/report.json']:
        row = json.loads(path.read_text())
        if row.get('completed_s') and row.get('motion_commanded'):
            reports.append(dict(path=str(path),
                preflight_s=row['motion_started_s'] - row['preflight_started_s'],
                public_motion_call_s=row['motion_returned_s'] - row['motion_started_s'],
                capture_wait_s=row['capture_gate']['elapsed_s']))
    waits = [r['capture_wait_s'] for r in reports]
    return dict(successful_phase_sum_s=active,
        workflow_to_validation_wall_s=state.get('calibration_elapsed_s'),
        baseline_to_goal_wall_s=json.loads((run / 'summary.json').read_text())['first_observation_to_probe_s'],
        park_s=sum(r['elapsed_s'] for r in phases if r['name'] == 'park' and r['status'] == 'completed'),
        reviewed_resumes=len(state.get('resumes', [])),
        uninterrupted_replay=False if state.get('resumes') else state['status'] == 'completed',
        moves=reports,
        totals={key: sum(r[key] for r in reports) for key in
                ('preflight_s', 'public_motion_call_s', 'capture_wait_s')},
        capture_wait_range_s=[min(waits), max(waits)] if waits else [],
        limitation='Successful-phase sum excludes diagnosis, rejected preflights, handover and parking; not a clean replay time.')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run', type=Path, required=True)
    a = p.parse_args()
    result = summarize(a.run)
    (a.run / 'workflow_timing.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
