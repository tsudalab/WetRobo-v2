"""Checkpoint target displacement and stale-grasp prevention, 2026-10-10.

Uses registered camera geometry, never commands motion. Transparent-object
positions are table-ray proxies, not ground-truth body centres. Repeatability
does not bound systematic parallax or segmentation error. Offline tests cover
decisions; physical tracking has not yet been validated.
"""
import json
import time
from pathlib import Path

import numpy as np

STATE = Path(__file__).with_name('target_state.json')
THRESHOLD_M = .010  # Provisional replan tolerance, not a collision margin.


def compare(before, after, up, threshold=THRESHOLD_M):
    """Conservatively invalidate goals on visible movement or uncertain data."""
    result = {'decision': 'hold', 'threshold_m': threshold}
    measured = all(all(key in item for key in ('support_m', 'spread_m', 'camera', 'unix_s')) for item in (before, after))
    if not measured:
        return dict(result, reason='Target missing, ambiguous, stale or unstable')
    if before.get('object_name', 'culture_flask') != after.get('object_name', 'culture_flask'):
        return dict(result, reason='Different object markers cannot establish displacement')
    if before['camera'] != after['camera'] or after['unix_s'] <= before['unix_s']:
        return dict(result, reason='Incomparable or reused frames')
    normal = np.asarray(up, float)
    normal /= np.linalg.norm(normal)
    delta = np.asarray(after['support_m']) - before['support_m']
    delta -= normal * (delta @ normal)
    distance = float(np.linalg.norm(delta))
    repeatability = before['spread_m'] + after['spread_m']
    result.update(estimated_delta_m=delta.tolist(), estimated_distance_m=distance,
                  repeatability_m=repeatability,
                  measurement='table-ray proxy; systematic error not bounded')
    if not before.get('ok') or not after.get('ok'):
        return dict(result, reason='Unstable measurements; distance is diagnostic only, goal remains invalid')
    if repeatability >= threshold / 2:
        return dict(result, reason='Position estimates vary too much')
    if distance + repeatability >= threshold:
        return dict(result, decision='retarget', reason='Old grasp target invalidated',
                    candidate_support_m=after['support_m'],
                    next_action='checked_vertical_retreat_then_fresh_plan')
    return dict(result, decision='continue', reason='No large displacement resolved')


def observe(camera, up, name='culture_flask', point=None):
    """Two fresh detections; save the exact masked frames beside the reports."""
    from hub import objects, vision, registry
    from PIL import Image, ImageDraw
    samples, evidence = [], []
    table = None
    previous = 0.
    try:
        for _ in range(2):
            frame = vision.snapshot(camera)
            if not 0 <= frame.age_s <= 5 or frame.unix_s <= previous:
                raise RuntimeError('Stale or repeated camera frame')
            # One fresh measured support plane for the stationary image pair.
            # Independent RANSAC refits must not masquerade as object motion.
            if table is None:
                table = vision.table_plane(frame)
            if point is None:
                hits = [h for h in objects.find(name, frame, table)['found'] if h['accepted']]
            else:
                # A freshly selected point on look's raw frame, never reused
                # across a movement. The named finder was tried by the caller.
                from hub import segment
                h,w=frame.rgb.shape[:2]
                uv=np.asarray(point,float)*[w,h]
                if np.any(uv<0) or np.any(uv>=[w,h]): raise ValueError('Point outside frame')
                result=segment.segment(frame.rgb,points=[uv.tolist()],part=True)
                if not result['masks'] or result['scores'][0]<.85:
                    raise RuntimeError('Pointed target segmentation uncertain')
                mask=result['masks'][0]; yy,xx=np.nonzero(mask)
                if mask.sum()>.01*w*h: raise RuntimeError('Point did not isolate the cap')
                hits=[{'_mask':mask,'box_rgb_xyxy':[int(xx.min()),int(yy.min()),int(xx.max()),int(yy.max())],
                       'measurement':vision.measure_mask(frame,mask,table)}]
            if len(hits) != 1:
                raise RuntimeError(f'Need exactly one accepted {name}')
            hit = hits[0]
            support_point = hit['measurement'].get('table_under_mask_centre_m')
            if support_point is None:
                raise RuntimeError('No table-ray position')
            support_point = vision.to_robot(camera, np.asarray([support_point], float))[0]
            if not np.isfinite(support_point).all():
                raise RuntimeError('Invalid target position')
            pixels = frame.rgb.copy()
            mask = hit['_mask']
            pixels[mask] = (.65 * pixels[mask] + .35 * np.array([0, 255, 255])).astype('uint8')
            picture = Image.fromarray(pixels)
            ImageDraw.Draw(picture).rectangle(hit['box_rgb_xyxy'], outline='cyan', width=3)
            path = STATE.with_name(f'target-{time.time_ns()}.jpg')
            picture.save(path)
            folder = registry.ROOT / 'state' / 'analysis' / 'labowner'
            folder.mkdir(parents=True, exist_ok=True)
            published = folder / path.name
            picture.save(published)
            evidence.append({'local': str(path), 'url': f'{registry.MONITOR_URL}/analysis/labowner/{path.name}'})
            samples.append(support_point)
            previous = frame.unix_s
        points = np.asarray(samples)
        centre = points.mean(axis=0)
        normal = np.asarray(up, float) / np.linalg.norm(up)
        deviations = points - centre
        deviations -= np.outer(deviations @ normal, normal)
        spread = float(np.max(np.linalg.norm(deviations, axis=1)))
        return {'ok': spread < THRESHOLD_M / 4, 'camera': camera, 'object_name': name,
                'unix_s': previous, 'support_m': centre.tolist(),
                'spread_m': spread, 'evidence': evidence, 'support_plane_camera': table}
    except Exception as exc:
        return {'ok': False, 'camera': camera, 'object_name': name, 'error': str(exc), 'evidence': evidence}


def save_state(observation, decision, stage):
    value = {'observation': observation, 'decision': decision, 'stage': stage,
             'recorded_unix_s': time.time()}
    temporary = STATE.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    temporary.replace(STATE)


def require_observation(observation):
    if not observation['ok']:
        raise RuntimeError('Target cannot be measured reliably; no target-directed action')


def require_close_ready(current, up):
    if not STATE.exists():
        raise RuntimeError('No verified descent checkpoint; do not close')
    prior = json.loads(STATE.read_text())
    if prior['stage'] != 'descent' or prior['decision']['decision'] != 'continue':
        raise RuntimeError('Grasp target invalidated; retreat and replan before closing')
    decision = compare(prior['observation'], current, up)
    if decision['decision'] != 'continue':
        save_state(current, decision, 'close_refused')
        raise RuntimeError('Flask moved or became uncertain since descent; replan')


def require_alignment_if_invalidated():
    if STATE.exists():
        prior = json.loads(STATE.read_text())
        if prior['decision']['decision'] != 'continue':
            raise RuntimeError('Old horizontal alignment invalidated; retreat and align first')


def finish(before, camera, up, stage, report):
    after = observe(camera, up, before.get('object_name', 'culture_flask'))
    decision = compare(before, after, up)
    report['target_after'] = after
    report['target_motion'] = decision
    save_state(after, decision, stage)
    return decision
