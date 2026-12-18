"""Measure saved turn/executor timings without hardware; created 2026-10-22.

Intervals are attributed to their starting log phase. Unlogged gaps remain
explicit; they are not assumed to be computation, motion or camera time.
"""
import argparse
from collections import defaultdict
import json
from pathlib import Path


def profile_cartesian(path, motion_logs):
    """Attribute an existing Cartesian call to native log phases; no hardware.

    First used 2026-10-24. Files are selected by the receipt's arm and dispatch
    interval. This requires exclusive own-lease execution; unmatched time stays
    explicitly unattributed rather than being labelled trajectory time.
    """
    receipt = json.loads(Path(path).read_text())
    start, end = receipt['started_s'], receipt['hold_completed_s']
    arm = receipt['before']['arm']
    if end < start:
        raise ValueError('Nonmonotonic receipt timestamps')
    phases = defaultdict(float)
    segments = []
    for log in sorted(Path(motion_logs).glob(arm+'-*')):
        try:
            stamp = float(log.name[len(arm)+1:])
        except ValueError:
            continue
        if not start <= stamp <= end or not log.is_file():
            continue
        rows = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
        if not rows:
            continue
        timing = defaultdict(float)
        for before, after in zip(rows, rows[1:]):
            duration = after['unix_s']-before['unix_s']
            if duration < 0:
                raise ValueError('Nonmonotonic native log')
            timing[before['phase']] += duration
            phases[before['phase']] += duration
        segments.append(dict(log=str(log), span_s=rows[-1]['unix_s']-rows[0]['unix_s'],
                             phases_s=dict(timing),
                             completion=[r for r in rows if r['phase'] in ('complete','fault','settle_end')]))
    logged = sum(s['span_s'] for s in segments)
    result = receipt.get('result') or {}
    return dict(receipt=str(path), hardware_motion=False, call_wall_s=end-start,
                logged_s=logged, outside_logs_s=end-start-logged,
                segment_count=len(segments), phases_s=dict(phases), segments=segments,
                nominal_pass_durations_s=[p['seconds'] for p in result.get('passes',[])],
                residual_mm=result.get('residual_mm'), within_tolerance=result.get('within_tolerance'),
                limitation='Per-move timing, not complete grasp-to-supported-release cycle timing')


def profile(path):
    receipt = json.loads(Path(path).read_text())
    result = receipt.get('result') or receipt.get('refusal_report') or {}
    rows = []
    phases = defaultdict(float)
    for segment in result.get('segments', []):
        log = Path(segment['stream']['log'])
        records = [json.loads(line) for line in log.read_text().splitlines() if line.strip()]
        timing = defaultdict(float)
        for before, after in zip(records, records[1:]):
            delta = after['unix_s'] - before['unix_s']
            if delta < 0:
                raise ValueError('Nonmonotonic executor log')
            timing[before['phase']] += delta
            phases[before['phase']] += delta
        rows.append(dict(phase=segment['phase'], log=str(log),
                         started_s=records[0]['unix_s'], ended_s=records[-1]['unix_s'],
                         span_s=records[-1]['unix_s']-records[0]['unix_s'],
                         phases_s=dict(timing),
                         remaining_deg=segment['task_endpoint_remaining_rad']*180/3.141592653589793))
    total = (receipt['finished_s']-receipt['started_s']
             if 'finished_s' in receipt and 'started_s' in receipt else None)
    return dict(receipt=str(path), adapter_s=total, goal_s=result.get('elapsed_s'),
                requested_deg=receipt['requested_angle_deg'], achieved_deg=result.get('achieved_angle_deg'),
                executor_spans_s=sum(row['span_s'] for row in rows),
                outside_executor_logs_s=None if total is None else total-sum(row['span_s'] for row in rows),
                goal_component_timings_s=result.get('timings_s'),
                phases_s=dict(phases), segments=rows,
                scene_refresh_reasons=[r['reason'] for r in result.get('scene_refreshes', [])],
                hardware_motion=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--receipt', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--cartesian-motion-logs', type=Path,
                        help='Profile Cartesian receipt using this hub state/motion directory')
    args = parser.parse_args()
    result = (profile_cartesian(args.receipt, args.cartesian_motion_logs)
              if args.cartesian_motion_logs else profile(args.receipt))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))
