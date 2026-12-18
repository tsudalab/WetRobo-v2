"""Small, resumable Decisions comparisons using the existing evaluation code.

Created 2026-10-09. Reuses models/decisions_api client, transforms and label
assessment. Default is dry-run: no credential lookup, HTTP, lease, or motion.
Live sends at most the requested number of attempts and checkpoints each one.
Unknown delivery is not retried automatically. Last validated by adapter tests.
"""
from __future__ import annotations

import copy
import fcntl
import gzip
import hashlib
import importlib
import json
from pathlib import Path
import sys
import time
import uuid

import numpy as np
from PIL import Image

from observation_gate import assess as image_quality
from bench_errors import Blocked

LEGACY = Path(__file__).resolve().parent.parent / 'decisions_api'


def legacy_modules():
    # Keep the existing client's prompts, credentials, transformations and scoring.
    sys.path.insert(0, str(LEGACY))
    return tuple(importlib.import_module(name) for name in ('client', 'conditions', 'evaluate'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def write(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    temporary.replace(path)


def capture(args, out):
    """Collect one fresh camera view with unknown labels. No arm imports."""
    sys.path.insert(0, str(args.hub_root))
    from hub import identity, objects, registry, vision
    client, conditions, _ = legacy_modules()
    frame = vision.snapshot(args.camera)
    quality = image_quality(frame.rgb, frame.age_s)
    out.mkdir(parents=True, exist_ok=True)
    write(out / 'quality.json', quality)
    if not quality['observation_usable']:
        raise Blocked('Decision用の新規画像が暗い/古い状態です。照明・配信を直してください')
    meta = json.loads((args.hub_root / 'state/frames' / f'{args.camera}.json').read_text())
    rotation = meta.get('display_rotated_cw_deg')
    if rotation not in (0, 90, 180, 270):
        raise Blocked('撮影時の表示回転が不明です')
    catalogue = objects.catalogue()
    write(out / 'catalogue.json', catalogue)
    # Table geometry is optional here: classification must not depend on arm calibration.
    try:
        plane = vision.table_plane(frame)
    except RuntimeError:
        plane = None
    found = {}
    for name in ('culture_flask', 'gripper'):
        result = objects.find(name, frame, plane)
        found[name] = {k: v for k, v in result.items() if k != 'found'}
        found[name]['found'] = [{k: v for k, v in h.items() if not k.startswith('_')}
                                for h in result['found']]
    write(out / 'measurements.json', dict(find_object=found))
    Image.fromarray(frame.rgb).save(out / 'rgb.jpg', quality=95)
    image_hash = hashlib.sha256((out / 'rgb.jpg').read_bytes()).hexdigest()
    labels = {q['name']: dict(value=None, status='unknown', reason='Needs review of this image',
                             evidence={'image_sha256': image_hash}) for q in client.questions(catalogue)}
    record = dict(id=args.camera + '_000', camera=args.camera, unix_s=frame.unix_s,
                  image='rgb.jpg', image_sha256=image_hash, display_rotated_cw_deg=rotation,
                  measurements='measurements.json', ground_truth=labels,
                  crop_ground_truth=copy.deepcopy(labels))
    (out / 'manifest.jsonl').write_text(json.dumps(record) + '\n')
    write(out / 'camera_metadata.json', meta)
    write(out / 'review_labels.json', dict(reviewer='FILL BEFORE APPLYING',
        method='Review upright and crop separately; missing detection is not a negative label',
        frames={record['id']: dict(image_sha256=image_hash, ground_truth=labels,
                                  crop_ground_truth=copy.deepcopy(labels))}))
    variants = conditions.prepare(record, out, out / 'review')
    member = identity.current_member()
    if member:
        monitor = args.hub_root / 'state/analysis' / member
        monitor.mkdir(parents=True, exist_ok=True)
        for mode in ('upright', 'crop'):
            if variants[mode]['path']:
                (monitor / f'{out.parent.name}-decisions-{mode}.jpg').write_bytes(
                    variants[mode]['path'].read_bytes())
    return dict(data=str(out), frame_id=record['id'], labels='all unknown until reviewed',
                api_calls=0, hardware_commands=0,
                review_images={mode: str(v['path']) if v.get('path') else None for mode, v in variants.items()},
                analysis_page=registry.MONITOR_URL + '/analysis/' + member if member else None)


def compare(args, out, modules=None):
    out.mkdir(parents=True, exist_ok=True)
    with (out / '.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('This comparison is already running in another process') from None
        return _compare(args, out, modules)


def _compare(args, out, modules=None):
    """Freeze requests before credential lookup; score only the provided labels."""
    client, conditions, evaluation = modules or legacy_modules()
    if not 1 <= args.max_calls <= 20:
        raise ValueError('max-calls must be 1..20')
    if not np.isfinite(args.budget_usd) or not 0 < args.budget_usd <= .90:
        raise ValueError('budget-usd must be positive and at most 0.90')
    modes = args.modes.split(',')
    if len(set(modes)) != len(modes) or not modes or any(m not in conditions.MODES for m in modes):
        raise ValueError('Choose distinct modes: upright,crop,sideways,text_only')
    frames = [json.loads(line) for line in (args.data / 'manifest.jsonl').read_text().splitlines() if line.strip()]
    frames = [f for f in frames if f['id'] == args.frame_id]
    if len(frames) != 1:
        raise ValueError('Select exactly one existing frame ID')
    frame = frames[0]
    catalogue = json.loads((args.data / 'catalogue.json').read_text())
    if out.exists() and (out / 'decisions.json').exists() and not args.resume:
        raise ValueError('Existing comparison requires --resume')
    out.mkdir(parents=True, exist_ok=True)
    variants = conditions.prepare(frame, args.data, out / 'preparations' / uuid.uuid4().hex[:8])
    requests, plans, wires = {}, [], {}
    for mode in modes:
        variant = variants[mode]
        entry = dict(mode=mode, status='pending')
        if 'skip_reason' in variant:
            entry.update(status='skipped', reason=variant['skip_reason'])
        else:
            req = client.build_request(variant['path'], catalogue, mode != 'text_only')
            wire = client.wire_bytes(req)
            requests[mode] = req
            entry.update(request_sha256=hashlib.sha256(wire).hexdigest(),
                         estimate=client.estimate_tokens(req), questions=len(req['questions']))
            wires[mode] = wire
        plans.append(entry)
    spec = dict(frame=frame, modes=modes, catalogue=catalogue,
                requests=[(p['mode'], p.get('request_sha256')) for p in plans],
                budget_usd=args.budget_usd, price_per_million=client.PRICE_PER_MILLION)
    fingerprint = digest(spec)
    path = out / 'decisions.json'
    if args.resume:
        if not path.is_file():
            raise ValueError('Resume directory has no decisions.json')
        state = json.loads(path.read_text())
        if state['fingerprint'] != fingerprint:
            raise ValueError('Data, labels, prompts, preprocessing, pricing or budget changed; use a new comparison')
        if any(p['status'] in ('in_flight', 'delivery_unknown', 'invalid_response') for p in state['requests']):
            raise ValueError('Uncertain prior delivery; inspect it before creating any new paid request')
    else:
        state = dict(fingerprint=fingerprint, frame_id=args.frame_id, source=str(args.data.resolve()),
            modes=modes, live=False, complete=False, advisory_only=True, motion_ready=False,
            budget_usd=args.budget_usd, requests=plans,
            pricing=dict(input_usd_per_million=client.PRICE_PER_MILLION,
                         source='https://developers.openai.com/api/docs/guides/decisions',
                         basis='response input tokens at standard rate; not an invoice'),
            notes=['One frame is not a generalization benchmark.',
                   'Per-question answers share one batch latency and token usage.',
                   'Unreviewed and cropped labels remain unknown; predictions never authorize motion.'])
    # Freeze only after resume compatibility checks; changed prompts must not
    # overwrite the original request artifact of a completed paid call.
    for mode, wire in wires.items():
        request_path = out / f'{mode}.request.json.gz'
        if not request_path.exists():
            with gzip.open(request_path, 'wb') as f:
                f.write(wire)
    def save():
        done = [p for p in state['requests'] if p['status'] == 'done']
        accounted = [p for p in state['requests'] if
                     type(p.get('response', {}).get('usage', {}).get('input_tokens')) is int
                     and p['response']['usage']['input_tokens'] >= 0]
        state['api_calls_completed'] = len(done)
        state['api_attempts'] = sum(p.get('attempts', 0) for p in state['requests'])
        state['input_tokens'] = sum(p['response']['usage']['input_tokens'] for p in accounted)
        state['actual_usage_cost_usd'] = state['input_tokens'] * client.PRICE_PER_MILLION / 1e6
        state['cost_accounting_complete'] = not any(p['status'] in (
            'in_flight', 'delivery_unknown', 'invalid_response') for p in state['requests'])
        state['latency_p50_s'] = evaluation.percentile([p['latency_s'] for p in done], .5)
        state['complete'] = all(p['status'] in ('done', 'skipped') for p in state['requests'])
        write(path, state)
    save()
    if not args.live:
        return dict(output=str(out), dry_run=True, planned_calls=len(requests),
                    api_calls_completed=state['api_calls_completed'], advisory_only=True)
    if state['complete']:
        return dict(output=str(out), complete=True, new_calls=0, advisory_only=True)
    key = None
    last_start, attempts = None, 0
    state['live'] = True
    for item in state['requests']:
        if item['status'] in ('done', 'skipped'):
            continue
        if attempts >= args.max_calls:
            break
        reserve = max(.01, item['estimate']['sensitivity_range'][1] * 20 * client.PRICE_PER_MILLION / 1e6)
        if state['actual_usage_cost_usd'] + reserve > args.budget_usd:
            item['error'] = 'Budget reservation prevents another call'
            save()
            break
        if key is None:
            key = client.load_key()
        if last_start is not None:
            time.sleep(max(0., 6.2 - (time.monotonic() - last_start)))
        attempts += 1
        item['attempts'] = item.get('attempts', 0) + 1
        item['status'] = 'in_flight'
        item['attempted_s'] = time.time()
        save()
        last_start = time.monotonic()
        try:
            response, latency = client.call(requests[item['mode']], key)
        except BaseException as exc:
            message = str(exc).replace(key, '[REDACTED]')
            item['error'] = message
            # Explicit rejection can be resumed; no automatic 429 retries or long sleep.
            item['status'] = 'rejected' if 'Decisions HTTP 429;' in message else 'delivery_unknown'
            save()
            raise
        item.update(response=response, latency_s=latency, status='invalid_response')
        save()  # Preserve the response before parsing/scoring, preventing paid replay after a crash.
        try:
            answers = client.validate_response(response, requests[item['mode']]['questions'])
            item['answers'] = [dict(answer=a, truth=conditions.truth_for(frame, item['mode'], a['name']),
                assessment=evaluation.assess(a, conditions.truth_for(frame, item['mode'], a['name'])))
                for a in answers]
            probabilities = {a['name']: a['probability'] for a in answers if a['type'] == 'predicate'}
            item['consistency_flags'] = []
            if probabilities.get('flask_on_table', 0) >= .5 and probabilities.get('flask_visible', 1) < .5:
                item['consistency_flags'].append('table_support_yes_but_flask_visible_no')
            if probabilities.get('gripper_holding_flask', 0) >= .5 and probabilities.get('flask_visible', 1) < .5:
                item['consistency_flags'].append('holding_yes_but_flask_visible_no')
            item['status'] = 'done'
            item.pop('error', None)
        finally:
            save()
    return dict(output=str(out), complete=state['complete'], new_calls=attempts,
                api_calls_completed=state['api_calls_completed'],
                actual_usage_cost_usd=state['actual_usage_cost_usd'], advisory_only=True)
