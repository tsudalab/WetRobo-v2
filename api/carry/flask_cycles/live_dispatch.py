"""Dispatch existing guarded flask primitives once, preserving native evidence.

Created 2026-10-13; offline tests validate dispatch bookkeeping, not hardware.
This module does not acquire a lease, decide visual predicates, or certify a
grasp. The coordinator supplies fresh reviewed evidence and owns the live lease.
Native primitive scripts remeasure the arm and enforce their existing guards.

API: prepare_action(config, phase, action_id, **inputs) returns plan.json;
execute_prepared(plan_path) returns a durable receipt. A claimed action without
a receipt is unresolved and is NEVER retried automatically. Preparation does
not move hardware. Only the explicit execute API/CLI starts a subprocess.

Config: hub_root, python, arm, camera, run_dir (all required).
Inputs: observation for close/lift/retreat/carry; reviewed_views for close/carry/
release; lift_report for carry/place/release; carry_report for place and optional
release; return_report for release; max_descent_m for descend. Carry also needs
raw_box, object_height_bound_m, direction, distance_m. Lift/retreat require
retreat_m. Optional table_point, axis, include_gripper_fingers, ignore,
reviewed_scene, placement_parent and duration_s are forwarded only where supported.

All paths are resolved at preparation. The original observation stays attached
to carries (its adjacent RGB-D archive is needed); close/retreat use an isolated
copy so their timestamped outputs cannot be confused with an earlier action.
"""
import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import time


ROOT = Path(__file__).resolve().parents[2]
PHASES = ('close', 'lift', 'retreat', 'carry', 'place', 'release', 'descend')


def _digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _write(path, data):
    path = Path(path)
    temporary = path.with_name(path.name + '.tmp')
    with temporary.open('w') as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _number(value, name, lower, upper):
    value = float(value)
    if not math.isfinite(value) or not lower <= value <= upper:
        raise ValueError(f'{name} must be within [{lower}, {upper}]')
    return value


def prepare_action(config, phase, action_id, **inputs):
    """Create an exclusive action plan; does not import hub or touch the arm."""
    if phase not in PHASES:
        raise ValueError(f'Unsupported phase: {phase}')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}', action_id):
        raise ValueError('action_id must be a safe, unique directory name')
    for key in ('hub_root', 'python', 'arm', 'camera', 'run_dir'):
        if not config.get(key):
            raise ValueError(f'Missing config: {key}')
    run_dir = Path(config['run_dir']).resolve()
    folder = run_dir / 'actions' / action_id
    folder.mkdir(parents=True, exist_ok=False)
    files = {}

    def source(name):
        path = Path(inputs[name]).resolve()
        if not path.is_file():
            raise ValueError(f'Missing {name}: {path}')
        files[str(path)] = _digest(path)
        return path

    def report(name):
        path = source(name)
        value = json.loads(path.read_text())
        recorded_arm = value.get('before', {}).get('arm')
        if recorded_arm and recorded_arm != config['arm']:
            raise ValueError(f'{name} belongs to another arm')
        return path

    def values(name, length):
        result = list(inputs[name])
        if len(result) != length or not all(math.isfinite(float(x)) for x in result):
            raise ValueError(f'Invalid {name}')
        return [str(float(x)) for x in result]

    python = str(Path(config['python']).resolve())
    hub = str(Path(config['hub_root']).resolve())
    output = folder / 'primitive'
    obs = None
    if phase in ('close', 'lift', 'retreat', 'carry'):
        observation = source('observation')
        obs = json.loads(observation.read_text())
        if (obs['arm'], obs['camera']) != (config['arm'], config['camera']):
            raise ValueError('Observation arm/camera differs from runtime config')
    if phase in ('close', 'lift', 'retreat'):
        episode = folder / 'episode'
        episode.mkdir()
        _write(episode / 'observation.json', obs)
        files[str(episode / 'observation.json')] = _digest(episode / 'observation.json')
        action = 'close' if phase == 'close' else 'retreat'
        command = [python, str(ROOT / 'see/molmo_er_grasp/finish_grasp.py'), action,
                   '--hub-root', hub, '--run-dir', str(episode)]
        report_pattern = str(episode / f'{action}-*' / 'report.json')
        if phase == 'close':
            duration = _number(inputs.get('close_duration_s', 1), 'close_duration_s', .1, 10)
            command += ['--reviewed-pregrasp', str(source('reviewed_views')),
                        '--close-duration-s', str(duration)]
        else:
            distance = _number(inputs['retreat_m'], 'retreat_m', .03, .1)
            command += ['--retreat-m', str(distance)]
            if inputs.get('include_gripper_fingers'):
                command += ['--include-gripper-fingers']
            if 'axis' in inputs:
                command += ['--axis', *values('axis', 3)]
            if 'table_point' in inputs:
                command += ['--table-point', *values('table_point', 2)]
    else:
        scripts = {'carry': 'carry/flask_cycles/translate.py', 'place': 'carry/flask_cycles/place.py',
                   'release': 'contact/contact_seek/release_after_return.py', 'descend': 'contact/contact_seek/run.py'}
        command = [python, str(ROOT / scripts[phase]), '--hub-root', hub,
                   '--output', str(output)]
        report_pattern = str(output / 'report.json')
        if phase == 'carry':
            archive = observation.parent / 'frame_1.npz'
            files[str(archive)] = _digest(archive)
            command += ['--observation', str(observation), '--lift-report', str(report('lift_report')),
                        '--reviewed-views', str(source('reviewed_views')),
                        '--raw-box', *values('raw_box', 4),
                        '--object-height-bound-m', str(_number(inputs['object_height_bound_m'], 'height bound', .001, .2)),
                        '--direction', *values('direction', 3),
                        '--distance-m', str(_number(inputs['distance_m'], 'distance_m', .01, .06))]
            if inputs.get('current_silhouette'):
                command += ['--current-silhouette', str(source('current_silhouette'))]
            if inputs.get('object_size_prior'):
                command += ['--object-size-prior', str(source('object_size_prior'))]
            if inputs.get('preserve_tool_axis'):
                command += ['--preserve-tool-axis']
            if 'tool_axis' in inputs:
                if inputs.get('preserve_tool_axis'):
                    raise ValueError('Explicit tool_axis and preserve_tool_axis are mutually exclusive')
                axis = values('tool_axis', 3)
                if math.sqrt(sum(float(value)**2 for value in axis)) <= 1e-12:
                    raise ValueError('Tool axis must be nonzero')
                command += ['--tool-axis', *axis]
            if inputs.get('reviewed_scene'):
                command += ['--reviewed-scene', str(source('reviewed_scene'))]
        elif phase == 'place':
            command += ['--lift-report', str(report('lift_report')), '--carry-report', str(report('carry_report'))]
            if inputs.get('settled_carry_views'):
                command += ['--settled-carry-views', str(source('settled_carry_views'))]
        elif phase == 'release':
            if config['camera'] != 'side':
                raise ValueError('Existing release primitive requires side camera; generalize native adapter first')
            command += ['--reviewed-views', str(source('reviewed_views')),
                        '--lift-report', str(report('lift_report')), '--return-report', str(report('return_report'))]
            if inputs.get('carry_report'):
                command += ['--translation-report', str(report('carry_report'))]
        elif phase == 'descend':
            command += ['--arm', config['arm'], '--camera', config['camera'],
                        '--max-descent-m', str(_number(inputs['max_descent_m'], 'max_descent_m', .001, .04)),
                        '--duration-s', str(_number(inputs.get('duration_s', 5), 'duration_s', 2, 15))]
            if inputs.get('ignore'):
                if not all(isinstance(x, str) and not x.startswith('-') for x in inputs['ignore']):
                    raise ValueError('Invalid contact-permitted object labels')
                command += ['--ignore', *inputs['ignore']]
            if inputs.get('reviewed_scene'):
                command += ['--reviewed-scene', str(source('reviewed_scene'))]
            if inputs.get('placement_parent'):
                command += ['--placement-parent', str(report('placement_parent'))]
            if 'table_point' in inputs:
                command += ['--table-point', *values('table_point', 2)]
    command += ['--execute']
    files[command[1]] = _digest(command[1])
    plan = {'schema': 1, 'action_id': action_id, 'phase': phase, 'arm': config['arm'],
            'camera': config['camera'], 'prepared_unix_s': time.time(), 'run_dir': str(run_dir),
            'command': command, 'cwd': str(ROOT), 'input_sha256': files,
            'primitive_report_pattern': report_pattern,
            'note': 'Preparation grants no motion authority; execute starts native guarded primitive using own lease.'}
    path = folder / 'plan.json'
    _write(path, plan)
    return path


def _extract_reports(plan):
    import glob
    reports = []
    for filename in sorted(glob.glob(plan['primitive_report_pattern'])):
        path = Path(filename)
        try:
            data = json.loads(path.read_text())
            # These are exact source values. Absence remains absence, never pass.
            audit = {key: data[key] for key in ('pose', 'path', 'sweep', 'payload_sweep',
                     'contact_load', 'operation', 'operations', 'error_report', 'motion',
                     'gripper_result', 'review', 'review_validation') if key in data}
            reports.append({'path': str(path), 'sha256': _digest(path),
                            'native_evidence': audit, 'report': data})
        except (OSError, ValueError) as exc:
            reports.append({'path': str(path), 'read_error': str(exc)})
    return reports


def execute_prepared(plan_path):
    """Start a prepared native primitive at most once; no guessed reconciliation.

    Returns status primitive_completed, primitive_failed, or outcome_unknown.
    primitive_completed means subprocess plus exactly one report succeeded; it
    does not establish visual grasp, support, or task success. Native evidence
    is embedded verbatim with the source path/hash. A previous receipt is read
    without another dispatch; an abandoned claim always raises RuntimeError.
    """
    plan_path = Path(plan_path).resolve()
    plan = json.loads(plan_path.read_text())
    folder = plan_path.parent
    receipt_path, claim_path = folder / 'receipt.json', folder / 'claim.json'
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if receipt['plan_sha256'] != _digest(plan_path):
            raise RuntimeError('Plan changed after dispatch')
        return receipt
    with (Path(plan['run_dir']) / '.dispatch.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another primitive is running in this coordinator')
        if claim_path.exists():
            raise RuntimeError('Existing dispatch claim has unresolved outcome; never redispatch')
        for path, digest in plan['input_sha256'].items():
            if _digest(path) != digest:
                raise RuntimeError(f'Prepared input changed: {path}')
        claim = {'action_id': plan['action_id'], 'plan_sha256': _digest(plan_path),
                 'claimed_unix_s': time.time(), 'coordinator_pid': os.getpid(),
                 'status': 'dispatch_claimed_outcome_unknown'}
        _write(claim_path, claim)
        started = time.time()
        returncode = None
        dispatch_error = None
        child = None
        with (folder / 'stdout.log').open('wb') as stdout, (folder / 'stderr.log').open('wb') as stderr:
            try:
                child = subprocess.Popen(plan['command'], cwd=plan['cwd'], stdout=stdout, stderr=stderr)
                _write(folder / 'process.json', {'pid': child.pid, 'started_unix_s': started,
                                               'command': plan['command']})
                returncode = child.wait()
            except BaseException as exc:
                dispatch_error = f'{type(exc).__name__}: {exc}'
                # Do not redispatch or invent completion if the coordinator is
                # interrupted. The caller handles native stop and reconciliation.
                if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                    _write(folder / 'interrupted.json', {'error': dispatch_error,
                           'pid': None if child is None else child.pid, 'outcome': 'unknown'})
                    raise
        reports = _extract_reports(plan)
        valid = len(reports) == 1 and 'report' in reports[0]
        if dispatch_error or returncode is None or not valid:
            status = 'outcome_unknown'
        elif returncode or reports[0]['report'].get('error'):
            status = 'primitive_failed'
        else:
            status = 'primitive_completed'
        receipt = {'schema': 1, 'action_id': plan['action_id'], 'phase': plan['phase'],
                   'arm': plan['arm'], 'camera': plan['camera'], 'status': status,
                   'plan_sha256': claim['plan_sha256'], 'command': plan['command'],
                   'started_unix_s': started, 'finished_unix_s': time.time(),
                   'exit_code': returncode, 'dispatch_error': dispatch_error,
                   'primitive_reports': reports,
                   'stdout_path': str(folder / 'stdout.log'), 'stderr_path': str(folder / 'stderr.log'),
                   'visual_outcome': 'not_inferred; coordinator must use fresh evidence'}
        _write(receipt_path, receipt)
        return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    prepare = sub.add_parser('prepare')
    prepare.add_argument('--config', type=Path, required=True)
    prepare.add_argument('--phase', choices=PHASES, required=True)
    prepare.add_argument('--action-id', required=True)
    prepare.add_argument('--inputs', type=Path, required=True)
    execute = sub.add_parser('execute')
    execute.add_argument('--plan', type=Path, required=True)
    args = parser.parse_args()
    if args.operation == 'prepare':
        path = prepare_action(json.loads(args.config.read_text()), args.phase, args.action_id,
                              **json.loads(args.inputs.read_text()))
        print(json.dumps({'plan': str(path), 'hardware_actions': False}))
    else:
        result = execute_prepared(args.plan)
        print(json.dumps(result, indent=2))
        if result['status'] != 'primitive_completed':
            raise SystemExit(1)


if __name__ == '__main__':
    main()
