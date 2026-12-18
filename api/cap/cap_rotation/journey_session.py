"""Join reviewed turn receipts to an ordered journey without inferring image approval.

Created2026-10-22. Called under the turn session lock. Newly executed angles stay
pending until an explicit, exact-receipt all-camera body review is supplied.
"""
import json
import math
from pathlib import Path
from rotation_journey import summarize


def read(path):
    return json.loads(Path(path).read_text())


def save(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(path)


def credit_reviewed(data, review):
    """Credit one exact pending receipt after actual image review; never move."""
    path = data.get('config', {}).get('journey')
    if not path:
        return
    pending = data.get('journey_pending')
    credit = review.get('journey_credit')
    if not pending:
        if credit:
            raise ValueError('No pending turn to credit')
        return
    if (not pending.get('views') or not pending.get('cameras') or
            not credit or credit.get('receipt') != pending['receipt'] or
            credit.get('views') != pending['views'] or
            credit.get('body_corotation_reviewed') is not True or
            not credit.get('image_evidence', '').strip() or
            set(credit.get('reviewed_cameras', [])) != set(pending['cameras'])):
        raise ValueError('Exact pending receipt and all-camera body review required before next turn')
    spec = read(path)
    item = {k: credit[k] for k in ('receipt', 'body_corotation_reviewed', 'image_evidence',
                                  'views', 'reviewed_cameras')}
    item['leg'] = pending['leg']
    matches = [v for v in spec['strokes'] if Path(v['receipt']).resolve() == Path(item['receipt']).resolve()]
    # A crash between the two atomic files must never double-count the turn.
    if matches:
        if matches != [item]:
            raise ValueError('Conflicting existing journey credit')
    else:
        spec['strokes'].append(item)
    summary = summarize(spec)  # Validate ordering, actual angle and restored profile before mutation.
    save(path, spec)
    save(Path(path).with_name('journey_progress.json'), summary)
    data.pop('journey_pending', None)


def result_with_journey(data, result):
    """Return verified totals and a separately marked uncredited physical turn."""
    path = data.get('config', {}).get('journey')
    if not path:
        return
    spec = read(path)
    rotation = result.get('rotation', {})
    angle = rotation.get('achieved_deg')
    if (rotation.get('attempted') and rotation.get('profile_restored') is True and
            angle is not None and math.isfinite(angle) and abs(angle) > 1e-9):
        capture = result.get('capture', {})
        snapshot = capture.get('snapshot', {})
        data['journey_pending'] = {
            'receipt': result['receipt'], 'views': snapshot.get('source'),
            'cameras': [f['camera'] for f in capture.get('cameras', [])],
            'leg': 'outbound' if angle * spec['outbound_sign'] > 0 else 'return',
            'achieved_deg': angle, 'snapshot': snapshot.get('url'),
            'status': 'needs_actual_body_corotation_review'}
    result['journey'] = {'verified': summarize(spec), 'pending': data.get('journey_pending')}
