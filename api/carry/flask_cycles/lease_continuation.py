"""Explicit same-owner lease continuation evidence; read-only, 2026-10-13.

Only an attributed no-reset/held-object confirmation can bridge expired lease
provenance. Current ownership and the intervening event log are checked anew;
old lease records never authorize motion. This module neither acquires a lease
nor commands an actuator. It does not waive a stop or another owner's takeover.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import time

from workflow import atomic_json, digest, finite, verify_files


def file_ref(path):
    path = Path(path).resolve()
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def audit_history(hub_root, arm, owner, before, current, now=None):
    now = time.time() if now is None else now
    start = before['lease'].get('acquired_at_s')
    if not finite(start) or start > now:
        raise ValueError('Historical lease acquisition time is required')
    with sqlite3.connect(f'file:{Path(hub_root)/"state/hub.sqlite"}?mode=ro', uri=True) as connection:
        row = connection.execute('SELECT holder,acquired_s,renewed_s,ttl_s FROM leases WHERE arm=?', (arm,)).fetchone()
        events = connection.execute('SELECT id,unix_s,kind,holder,detail FROM events WHERE arm=? '
                                    'AND unix_s>=? AND unix_s<=? ORDER BY id', (arm, start, now)).fetchall()
    if not row or row[0] != owner or row[2]+row[3] <= now:
        raise ValueError('Current own live lease required for continuation')
    if digest([arm, owner, row[1]]) != current['lease']['id']:
        raise ValueError('New lease differs from current registry acquisition')
    records = [dict(zip(('id', 'unix_s', 'kind', 'holder', 'detail'), event)) for event in events]
    if any(event['kind'] == 'stop' for event in records):
        raise ValueError('A stop occurred since the historical lease; continuation is forbidden')
    if any(event['kind'] in ('acquire', 'renew') and event['holder'] != owner for event in records):
        raise ValueError('Another owner acquired the arm; explicit continuation cannot override it')
    if not any(event['kind'] == 'acquire' and event['holder'] == owner and
               abs(event['unix_s']-row[1]) < 1 for event in records):
        raise ValueError('New own acquisition is missing from event history')
    return {'database': str(Path(hub_root)/'state/hub.sqlite'), 'from_s': start, 'through_s': now,
            'events': records, 'no_stop_or_other_owner_in_recorded_history': True,
            'current_public_lease_id': current['lease']['id'],
            'scope': 'Recorded lease/stop history; no-reset and held-object continuity remain attributed confirmations.'}


def validate(manifest, before, current, native_reference, profile, hub_root, now=None):
    now = time.time() if now is None else now
    for key in ('actor', 'reason'):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            raise ValueError('Lease continuation requires attributed '+key)
    for key in ('no_reset_confirmed', 'held_payload_continuity_confirmed'):
        if manifest.get(key) is not True:
            raise ValueError('Lease continuation requires explicit '+key)
    if (manifest.get('old_lease_id') != before['lease']['id'] or
            manifest.get('new_lease_id') != current['lease']['id'] or
            manifest.get('native_report_sha256') != native_reference['sha256']):
        raise ValueError('Lease continuation does not match the old/new lease and native source')
    if before['lease'].get('owner') != profile['owner'] or current['lease'].get('owner') != profile['owner']:
        raise ValueError('Lease continuation is only for the same owner')
    if current['lease'].get('own_token_confirmed') is not True or current['lease'].get('valid_until_s', 0) <= now:
        raise ValueError('Current own token and live lease must be confirmed')
    path = Path(manifest['confirmation_observation'])
    if file_ref(path)['sha256'] != manifest.get('confirmation_observation_sha256'):
        raise ValueError('Root-confirmed observation hash changed')
    confirmation = json.loads(path.read_text())
    verify_files(confirmation)
    if digest(confirmation['measured_state']) != confirmation['measured_state_sha256']:
        raise ValueError('Root-confirmed measured state hash mismatch')
    for key in ('physical_arm', 'calibration', 'scene_revision'):
        if confirmation[key] != current[key] or before[key] != current[key]:
            raise ValueError('Lease continuation context changed: '+key)
    if confirmation['lease']['id'] != current['lease']['id']:
        raise ValueError('Root confirmation belongs to another lease')
    if confirmation.get('stop_requested') or confirmation.get('native_guard_fault'):
        raise ValueError('Root confirmation contains a stop or native fault')
    if confirmation.get('capture', {}).get('stationary') is not True:
        raise ValueError('Root-confirmed observation was not stationary')
    # Same explicit review deadline as image decisions; no silent age extension.
    maximum_age = profile['reasoning_max_age_s']
    if not all(0 <= now-frame['captured_at_s'] <= maximum_age for frame in confirmation['frames']):
        raise ValueError('Root-confirmed held-object observation expired; refresh it')
    history = audit_history(hub_root, profile['physical_arm'], profile['owner'], before, current, now)
    return confirmation, history


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('config', 'native-report', 'before-observation', 'confirmation-observation', 'output-config'):
        parser.add_argument('--'+name, type=Path, required=True)
    parser.add_argument('--actor', required=True); parser.add_argument('--reason', required=True)
    parser.add_argument('--no-reset-confirmed', action='store_true', required=True)
    parser.add_argument('--held-continuity-confirmed', action='store_true', required=True)
    parser.add_argument('--post-cleanup-reconciliation', type=float, nargs=3,
                        metavar=('Q_RAD', 'JAW_M', 'APERTURE_RATIO'),
                        help='Explicit bounded FK/RGB cleanup policy; does not change ordinary review tolerances')
    parser.add_argument('--current-hold-reassessment', type=float, nargs=3,
                        metavar=('Q_RAD', 'JAW_M', 'APERTURE_RATIO'),
                        help='Attributed current held-object reassessment preserving original native history; q<=0.01, jaw/flange<=0.003')
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    profile = config['profile'] if isinstance(config['profile'], dict) else json.loads(Path(config['profile']).read_text())
    before = json.loads(args.before_observation.read_text()); current = json.loads(args.confirmation_observation.read_text())
    reference = file_ref(args.native_report)
    confirmation = file_ref(args.confirmation_observation)
    manifest = {'actor': args.actor, 'reason': args.reason, 'created_at_s': time.time(),
        'old_lease_id': before['lease']['id'], 'new_lease_id': current['lease']['id'],
        'native_report_sha256': reference['sha256'], 'confirmation_observation': confirmation['path'],
        'confirmation_observation_sha256': confirmation['sha256'],
        'no_reset_confirmed': args.no_reset_confirmed,
        'held_payload_continuity_confirmed': args.held_continuity_confirmed}
    _, history = validate(manifest, before, current, reference, profile, config['hub_root'])
    manifest['recorded_history_at_creation'] = history
    config['lease_continuation'] = manifest
    if args.post_cleanup_reconciliation:
        values = args.post_cleanup_reconciliation
        if not all(finite(value) and 0 < value <= maximum for value, maximum in zip(values, (.005, .003, .01))):
            raise ValueError('Cleanup reconciliation exceeds its explicit bounded policy')
        config['post_cleanup_reconciliation'] = dict(zip(('q_rad', 'jaw_m', 'aperture_ratio'), values))
    if args.current_hold_reassessment:
        if args.post_cleanup_reconciliation:
            raise ValueError('Choose exactly one explicit reconciliation policy')
        values = args.current_hold_reassessment
        if not all(finite(value) and 0 < value <= maximum for value, maximum in zip(values, (.01, .003, .01))):
            raise ValueError('Current-hold reassessment exceeds its explicit bounded policy')
        config.pop('post_cleanup_reconciliation', None)
        config['current_hold_reassessment'] = {
            **dict(zip(('q_rad', 'jaw_m', 'aperture_ratio'), values)),
            'actor': args.actor, 'reason': args.reason, 'held_payload_continuity_confirmed': True,
            'native_report_digest': digest(json.loads(args.native_report.read_text())),
            'confirmation_observation': confirmation,
            'scope': 'Current held-object state reassessment; preserves historical lift and ordinary continuity limits.'}
    if args.output_config.exists():
        raise FileExistsError('Never overwrite a lease-continuation record')
    atomic_json(args.output_config, config)
    print(json.dumps({'config': str(args.output_config), 'history': history, 'hardware_actions': False}, indent=2))


if __name__ == '__main__':
    main()
