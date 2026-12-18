"""Summarize actual live-trial artifacts without cameras or motion, 2026-10-13.

Reads native reports, durable subprocess receipts and attributed image reviews.
Deduplicates copied receipts/reports, includes directly executed scripts outside
actions/, and keeps motor measurements separate from qualitative object claims.
No success rate or autonomous-cycle certification is inferred from these files.
Safe to run during recording: unfinished/unreadable JSON is listed, not guessed.
"""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import time


def sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def read(path, errors):
    try:
        data = Path(path).read_bytes()
        return json.loads(data), sha_bytes(data)
    except (OSError, ValueError) as exc:
        errors.append({'path': str(path), 'read_error': str(exc)})
        return None, None


def number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def phase_of(report, metadata):
    if metadata.get('phase'):
        return metadata['phase']
    if report.get('kind') == 'reviewed_exact_pixel_lift':
        return 'lift'
    if report.get('action') == 'close':
        return 'close'
    if report.get('action') == 'retreat':
        return 'lift_or_retreat_unspecified'
    if 'payload_sweep' in report or 'payload_assumptions' in report:
        return 'carry'
    if 'carry_report' in report and 'operations' in report:
        return 'place'
    if 'gripper_result' in report and 'return_report' in report:
        return 'release'
    return 'descend' if 'execute_requested' in report or 'operation' in report else 'unknown'


def dispatch_status(report):
    """Native operation/error receipts outrank a wrapper's intention to call it."""
    explicit = []
    operations = report.get('operations', []) or ([report['operation']] if report.get('operation') else [])
    for operation in operations + [report.get('error_report', {})]:
        if isinstance(operation.get('dispatch_attempted'), bool):
            explicit.append(operation['dispatch_attempted'])
    if explicit:
        return any(explicit), 'native_operation_or_error_report'
    if isinstance(report.get('dispatch_attempted'), bool):
        return report['dispatch_attempted'], 'primitive_wrapper'
    if report.get('execute_requested') is False:
        return False, 'preview_only'
    return None, 'unknown_no_native_dispatch_receipt'


def classify(report, dispatched):
    error = report.get('error')
    if report.get('execute_requested') is False and not dispatched:
        return 'preview_failed' if error else 'preview_completed'
    if not error:
        return 'primitive_completed' if dispatched is True else 'no_dispatch_or_unconfirmed'
    if dispatched is False:
        return 'preflight_rejected_no_actuator_dispatch'
    if dispatched is True:
        # This is attribution of an explicit native error, not inference from
        # a high torque sample or expected contact-seeking load event.
        if re.search(r'torque.{0,40}(guard|limit|trip)|tracking.{0,40}(guard|fault|trip)|guard.{0,30}tripp', str(error), re.I):
            return 'physical_guard_error_reported'
        return 'post_dispatch_error_not_classified_as_guard'
    return 'error_with_unknown_dispatch_state'


def refusal_detail(report, dispatched):
    """Name an actual freshness refusal without treating native status=fault as contact."""
    native = report.get('error_report', {})
    message = str(report.get('error') or native.get('error') or '')
    if 'Contact-search scene exceeded 30 second dispatch age' not in message:
        return None
    return {'kind': 'scene_freshness_preflight_refusal',
            'failed_stage_dispatched': native.get('dispatch_attempted'),
            'any_stage_dispatched': dispatched,
            'native_status': native.get('status'),
            'measured_at_stop': native.get('measured_at_stop'),
            'interpretation': 'Freshness validation failed; native status=fault alone is not a physical guard trip.'}


def compact_action(path, report, digest, metadata):
    dispatched, dispatch_source = dispatch_status(report)
    start, end = metadata.get('started_unix_s'), metadata.get('finished_unix_s')
    timing_scope = 'subprocess_including_preflight_and_cleanup'
    if not number(start) or not number(end):
        start = report.get('image_before', {}).get('frame_unix_s')
        end = report.get('image_after', {}).get('frame_unix_s')
        timing_scope = 'native_image_interval_only_not_full_subprocess'
    interval = {'start_s': start, 'end_s': end, 'scope': timing_scope,
                'elapsed_s': end-start if number(start) and number(end) and end >= start else None}
    row = {'source': str(path), 'sha256': digest, 'aliases': [],
        'phase': phase_of(report, metadata), 'action_id': metadata.get('action_id'),
        'physical_arm': report['before'].get('arm'), 'dispatch_attempted': dispatched,
        'dispatch_evidence': dispatch_source, 'classification': classify(report, dispatched),
        'error': report.get('error'), 'timing': interval,
        'receipt_sources': metadata.get('receipt_sources', [])}
    detail = refusal_detail(report, dispatched)
    if detail is not None:
        row['refusal_detail'] = detail
    if report.get('measured_jaw_retreat'):
        row['jaw_rise'] = report['measured_jaw_retreat']
    if report.get('measured_jaw_delta_m'):
        delta = report['measured_jaw_delta_m']
        row['jaw_carry_delta_m'] = delta
        row['jaw_carry_distance_m'] = math.sqrt(sum(x*x for x in delta))
    operations = report.get('operations') or ([report['operation']] if report.get('operation') else [])
    row['contact_searches'] = [{key: operation[key] for key in
        ('status', 'dispatch_attempted', 'measured_at_stop', 'table_contact_confirmed') if key in operation}
        for operation in operations]
    grip = report.get('gripper_result')
    if grip:
        row['gripper'] = {key: grip[key] for key in ('commanded', 'measured', 'start_measured',
            'requested_duration_s', 'command_ramp_elapsed_s', 'feedback_wait_s',
            'physical_completion_time_s', 'gripper_settled', 'signed_progress_ratio') if key in grip}
        row['gripper']['interpretation'] = 'Command ramp and stable aperture are not measured finger-travel duration or grasp proof.'
    for key in ('settled_carry_reconciliation', 'carry_aperture_change_ratio'):
        if key in report:
            row[key] = report[key]
    if report.get('settled_observation'):
        row['post_cleanup_settled'] = report['settled_observation'].get('settled')
    return row


def summarize(trial):
    trial = Path(trial).resolve()
    errors, metadata, copied_source_paths = [], {}, set()
    # Both action and handoff receipts may embed the same native report.
    for path in sorted(trial.rglob('*receipt.json')):
        receipt, _ = read(path, errors)
        if not isinstance(receipt, dict) or not receipt.get('primitive_reports'):
            continue
        for entry in receipt['primitive_reports']:
            if not entry.get('path'):
                continue
            native_path = Path(entry['path']).resolve()
            copied_source_paths.add(native_path)
            info = metadata.setdefault(native_path, {key: receipt.get(key) for key in
                ('phase', 'action_id', 'started_unix_s', 'finished_unix_s')})
            info.setdefault('receipt_sources', []).append(str(path))
    reports, by_digest = [], {}
    paths = set(trial.rglob('report.json')) | copied_source_paths
    # Prefer actual process timing if an identical report was copied elsewhere.
    for path in sorted(paths, key=lambda p: (p.resolve() not in metadata, str(p))):
        native, digest = read(path, errors)
        if (not isinstance(native, dict) or not isinstance(native.get('before'), dict) or
                not native['before'].get('arm') or 'after' not in native or
                not any(key in native for key in ('dispatch_attempted', 'execute_requested', 'operation', 'gripper_result'))):
            continue
        if digest in by_digest:
            by_digest[digest]['aliases'].append(str(path))
            continue
        row = compact_action(path, native, digest, metadata.get(path.resolve(), {}))
        reports.append(row); by_digest[digest] = row
    reports.sort(key=lambda row: row['timing']['start_s'] if number(row['timing']['start_s']) else math.inf)
    reviews, seen_requests = [], set()
    for path in sorted(trial.rglob('decision.json')):
        decision, decision_sha = read(path, errors)
        if not isinstance(decision, dict) or not decision.get('request_id') or decision['request_id'] in seen_requests:
            continue
        seen_requests.add(decision['request_id'])
        state, _ = read(path.parent / 'state.json', errors)
        packet, _ = read(path.parent / 'request.json', errors)
        if not isinstance(state, dict) or not isinstance(packet, dict):
            continue
        accepted = any(item.get('request', {}).get('id') == decision['request_id'] and
                       item.get('decision') == decision for item in state.get('interventions', []))
        native_source, _ = read(path.parent / 'native_source.json', errors)
        reviews.append({'source': str(path), 'sha256': decision_sha,
            'request_id': decision['request_id'], 'phase': packet.get('phase'), 'leg': packet.get('leg'),
            'created_at_s': packet.get('created_at_s'), 'actor': decision.get('actor'),
            'choice': decision.get('choice'), 'verdict': decision.get('verdict'),
            'accepted_by_intervention': accepted, 'native_source': native_source,
            'visible_region': decision.get('visible_evidence', {}).get('visible_region'),
            'reason': decision.get('reason'), 'viewed_frame_keys': decision.get('viewed_frame_keys', []),
            'qualitative_only': True})
    reviews.sort(key=lambda row: row.get('created_at_s') or 0)
    # Repeated held reviews of one unchanged lift are one reviewed event, not
    # independent successful grasps. Keep every review separately for cost.
    reviewed_events = {}
    for row in reviews:
        if not row['accepted_by_intervention']:
            continue
        source = row.get('native_source') or {}
        key = (source.get('sha256') or source.get('path'), row['phase'])
        reviewed_events[key] = {'native_source': source, 'phase': row['phase'], 'leg': row['leg'],
            'latest_accepted_verdict': row['verdict'], 'review_source': row['source'],
            'qualitative_only': True}
    session, _ = read(trial / 'continuous_video/session.json', errors)
    recording, _ = read(trial / 'continuous_video/status.json', errors)
    session = session or {}; recording = recording or {}
    # status.json is a capture heartbeat and may remain "recording" after the
    # independent finalizer publishes the movie. session.json owns lifecycle.
    recording_status=session.get('status',recording.get('status','unknown'))
    start = session.get('started_unix_s')
    end = recording.get('latest_frame', {}).get('frame_unix_s')
    sessions=[]
    for session_path in sorted(trial.glob('continuous_video*/session.json')):
        lifecycle,_=read(session_path,errors)
        heartbeat,_=read(session_path.parent/'status.json',errors)
        lifecycle=lifecycle or {};heartbeat=heartbeat or {}
        sessions.append({'directory':str(session_path.parent),
            'status':lifecycle.get('status',heartbeat.get('status','unknown')),
            'start_s':lifecycle.get('started_unix_s'),
            'last_recorded_frame_s':heartbeat.get('latest_frame',{}).get('frame_unix_s'),
            'end_reason':lifecycle.get('end_reason'),'url':lifecycle.get('url'),
            'frame_count':heartbeat.get('frame_count',lifecycle.get('frame_count'))})
    sessions.sort(key=lambda row:row['start_s'] or 0)
    gaps=[{'after_session':a['directory'],'before_session':b['directory'],
           'start_s':a['last_recorded_frame_s'],'end_s':b['start_s'],
           'duration_s':b['start_s']-a['last_recorded_frame_s']}
          for a,b in zip(sessions,sessions[1:])
          if number(a['last_recorded_frame_s']) and number(b['start_s']) and
             b['start_s']>a['last_recorded_frame_s']]
    counts = Counter(row['classification'] for row in reports)
    process_elapsed = sum(row['timing']['elapsed_s'] or 0 for row in reports
                          if row['timing']['scope'] == 'subprocess_including_preflight_and_cleanup')
    return {'schema': 'live-trial-artifact-summary-v1', 'trial': str(trial),
        'generated_at_s': time.time(), 'hardware_actions': False,
        'provisional': any(row['status']!='published' for row in sessions) if sessions else True,
        'recording_sessions':sessions,'recording_gaps':gaps,
        'full_task_continuously_recorded':False,
        'continuous_session': {'status': recording_status,
            'start_s': start, 'last_recorded_frame_s': end,
            'elapsed_to_last_recorded_frame_s': end-start if number(start) and number(end) else None,
            'frame_count': recording.get('frame_count'),
            'scope': 'Includes planning, review, development and waiting; not pure actuator or clean-cycle time'},
        'counts': {'unique_native_reports': len(reports), 'classifications': dict(counts),
            'completed_native_calls_by_phase': dict(Counter(row['phase'] for row in reports
                if row['classification'] == 'primitive_completed')),
            'recorded_attributed_review_decisions': len(reviews),
            'accepted_review_decisions': sum(r['accepted_by_intervention'] for r in reviews),
            'unique_qualitatively_reviewed_events': len(reviewed_events),
            'review_verdicts': dict(Counter(r['verdict'] for r in reviews if r['accepted_by_intervention']))},
        'known_subprocess_elapsed_sum_s': process_elapsed,
        'actual_jaw_and_gripper_measurements': [
            {key: row[key] for key in ('source', 'phase', 'classification', 'jaw_rise',
             'jaw_carry_delta_m', 'jaw_carry_distance_m', 'gripper') if key in row}
            for row in reports if any(key in row for key in ('jaw_rise', 'jaw_carry_delta_m', 'gripper'))],
        'actions': reports, 'llm_file_handoff_reviews': reviews,
        'qualitative_physical_outcomes': list(reviewed_events.values()),
        'quantitative_target_displacement': 'Not calculated: jaw travel is not flask-reference displacement.',
        'success_rate': None, 'success_rate_reason': 'One commissioning trial and repeated reviews do not establish a success rate.',
        'full_cycle_certified': False,
        'limitations': ['Direct-script timings use image intervals where no subprocess receipt exists.',
            'Native report dispatch flags can precede physical movement; operation/error flags take precedence when present.',
            'Guard classification attributes explicit error text; contact-search load events are not automatically guard faults.',
            'No independent visual adjudication is performed; qualitative outcomes cite the actual attributed review.',
            'Review counts count recorded decisions, not hidden API token usage or every conversational reasoning step.',
            'Same-episode repeated image reviews are not additional grasp trials.'],
        'unreadable_or_in_progress_sources': errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trial', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    result = summarize(args.trial)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    temporary = args.output.with_suffix(args.output.suffix + '.tmp')
    temporary.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    temporary.replace(args.output)
    print(json.dumps({'output': str(args.output), 'counts': result['counts'],
                      'provisional':result['provisional'],
                      'recording_sessions':result['recording_sessions'],
                      'recording_gaps':result['recording_gaps']}, indent=2))


if __name__ == '__main__':
    main()
