"""Compose fitted motion/refresh with reviewed current hull and centering.

Created 2026-10-24. Imports existing stages, preserves motion verdicts, and never
replays a prepared movement. Actual new outlines require a reviewer or resume.
"""
import argparse
import inspect
import json
from pathlib import Path
import sys
import time
import numpy as np

from fit_move_capture import (fit_move_capture, refresh_fit_capture, validate_review,
                              _fitted_move_receipt, read, save, locked)
from reviewed_vertical_move import append_api_search, _validate_search
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'microscope/stage_support_review'))
from current_view_hull import measure_captured_hull, propose_centering


def current_state(hub_root, arm):
    sys.path.insert(0, str(hub_root))
    from hub.motion import Arm
    return Arm(arm).state()


def discover(result, *, query, limit, hub_root, output):
    """Reuse catalog discovery before the next stage, retaining each attempt."""
    discovery = dict(status='discovery', stages={}, motion_commanded=False,
                     receipt=str(output/'discovery.json'))
    found = append_api_search(discovery, query=query, limit=limit, hub_root=hub_root)
    stage = found['stages']['find_api']
    result.setdefault('search_history', []).append(stage)
    result['stages']['find_api'] = stage
    return stage['status'] == 'returned'


def prepare(result, *, fit_options, receipt, output):
    """Call exactly one imported operation, then bind its actual captured frames."""
    if receipt is not None:
        lower = read(_fitted_move_receipt(read(receipt)))
        result['hub_root'] = lower['hub_root']
        first = refresh_fit_capture(receipt, output=output/'refresh')
        capture = first.get('stages', {}).get('refresh', {}).get('stages', {}).get('capture_refresh', {})
    else:
        result['hub_root'] = str(fit_options['hub_root'])
        first = fit_move_capture(**fit_options, output=output/'fit')
        capture = first.get('stages', {}).get('move_capture', {}).get('stages', {}).get('capture_refresh', {})
    result['stages']['fit_or_refresh'] = first
    movement_status = first.get('stages', {}).get('source', {}).get('movement_status', first['status'])
    result.update(movement_status=movement_status, motion_commanded=first.get('motion_commanded', False),
                  motion_outcome_unknown=first.get('motion_outcome_unknown', False))
    if result['motion_outcome_unknown'] or capture.get('status') != 'needs_image_review':
        result['status'] = 'first_stage_requires_recovery'
        return
    capture_report = Path(capture['output']).resolve()/'report.json'
    result.update(capture_report=str(capture_report), arm=read(capture_report)['after']['arm'],
                  status='needs_outline_review')


def measure(result, *, selections, output):
    """Validate the prepared pose and reuse its images through the lower hull API."""
    config = result['hull_options']
    views = read(result['capture_report'])
    validate_review(current_state(result['hub_root'], result['arm']), views,
        max_review_age_s=config['max_frame_age_s'],
        max_pose_change_rad=config['max_pose_change_rad'],
        max_aperture_change=config['max_aperture_change'])
    selection = read(selections) if isinstance(selections, (str, Path)) else selections
    save(output/'selections.json', selection)
    tick = time.monotonic()
    hull = measure_captured_hull(hub_root=result['hub_root'], arm=result['arm'],
        selections=output/'selections.json', output=output/'hull',
        capture_report=result['capture_report'], padding_px=config['padding_px'],
        max_frame_age_s=config['max_frame_age_s'], max_frame_span_s=config['max_frame_span_s'])
    result['stages']['hull'] = hull
    if 'support_projection' in hull:
        result['stages']['centering'] = propose_centering(hull['vertices_robot_m'],
            [row['support_robot_m'] for row in hull['support_projection']['alternatives']],
            hull['vertical'], margin_m=config['margin_m'], max_translation_m=config['max_translation_m'])
    result['hull_elapsed_s'] = time.monotonic()-tick
    result['status'] = 'needs_hull_result_review'


def fit_capture_and_hull(*, output, fit_options=None, receipt=None, selections=None,
                         reviewer=None, resume=False, query=None, limit=7, margin_m=.005,
                         max_translation_m=.12, padding_px=2., max_frame_age_s=120.,
                         max_frame_span_s=.5, max_pose_change_rad=.0015,
                         max_aperture_change=.01):
    """Fit/refresh once, review new outlines, then measure and propose centering.

    A reviewer receives the prepared result and returns the current selection
    dictionary. Without a reviewer, resume with --selections after image review.
    Both modes reuse the same images and preserve the complete first-stage result.
    Optional query/limit run find_api first; suggestions never choose or execute
    actions. A search error prevents the next stage, without replaying motion.
    """
    if query is not None:
        _validate_search(query, limit)
    output = Path(output).resolve()
    destination = output/'composition.json'
    config = dict(margin_m=margin_m, max_translation_m=max_translation_m,
        padding_px=padding_px, max_frame_age_s=max_frame_age_s,
        max_frame_span_s=max_frame_span_s, max_pose_change_rad=max_pose_change_rad,
        max_aperture_change=max_aperture_change)
    if (not all(np.isfinite(v) and v >= 0 for v in config.values())
            or any(config[k] <= 0 for k in config if k not in ('margin_m', 'padding_px'))):
        raise ValueError('Finite positive bounds required; margin/padding may be zero')
    if resume:
        if any(x is not None for x in (fit_options, receipt, reviewer)) or selections is None:
            raise ValueError('Resume needs current selections and saved configuration only')
    else:
        if (fit_options is None) == (receipt is None) or selections is not None:
            raise ValueError('Choose fit_options or receipt; review outlines after this stage')
        if reviewer is not None and not callable(reviewer):
            raise ValueError('reviewer must be callable')
        if fit_options is not None:
            if 'output' in fit_options:
                raise ValueError('Composition owns fit output')
            inspect.signature(fit_move_capture).bind(**fit_options, output=None)
        output.mkdir(parents=True, exist_ok=False)
    with locked(destination):
        if resume:
            result = read(destination)
            if result['status'] != 'needs_outline_review':
                raise RuntimeError('Stage already attempted or unresolved; no automatic replay')
        else:
            result = dict(status='preparing', stages={}, receipt=str(destination),
                started_s=time.time(), hull_options=config, motion_commanded=False,
                motion_outcome_unknown=False,
                release_authorized=False)
            save(destination, result)
        if query is not None:
            hub_root = (result['hub_root'] if resume else fit_options['hub_root']
                        if fit_options is not None else
                        read(_fitted_move_receipt(read(receipt)))['hub_root'])
            if not discover(result, query=query, limit=limit, hub_root=hub_root, output=output):
                if not resume:
                    result['status'] = 'search_error'
                result['elapsed_s'] = time.time()-result['started_s']
                save(destination, result)
                return result
            save(destination, result)
        if not resume:
            result['motion_outcome_unknown'] = bool(fit_options and fit_options.get('execute'))
            save(destination, result)
            try:
                prepare(result, fit_options=fit_options, receipt=receipt, output=output)
            except Exception as exc:
                result.update(status='prepare_error', error=f'{type(exc).__name__}: {exc}')
            finally:
                result['elapsed_s'] = time.time()-result['started_s']
                save(destination, result)
            if result['status'] != 'needs_outline_review' or reviewer is None:
                return result
            selections = reviewer(result)
        result['status'] = 'hull_pending'
        save(destination, result)
        try:
            measure(result, selections=selections, output=output)
        except Exception as exc:
            result.update(status='hull_error', error=f'{type(exc).__name__}: {exc}')
        finally:
            result['elapsed_s'] = time.time()-result['started_s']
            save(destination, result)
        return result


def main():
    parser = argparse.ArgumentParser(description=fit_capture_and_hull.__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--fit-options', type=Path)
    parser.add_argument('--receipt', type=Path)
    parser.add_argument('--selections', type=Path)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--find-api-query', dest='query')
    parser.add_argument('--find-api-limit', dest='limit', type=int, default=7)
    for key, default in [('margin-m', .005), ('max-translation-m', .12), ('padding-px', 2.),
                         ('max-frame-age-s', 120.), ('max-frame-span-s', .5),
                         ('max-pose-change-rad', .0015), ('max-aperture-change', .01)]:
        parser.add_argument('--'+key, type=float, default=default)
    options = vars(parser.parse_args())
    if options['fit_options'] is not None:
        options['fit_options'] = read(options['fit_options'])
    result = fit_capture_and_hull(**options)
    print(json.dumps(result))
    if (result['status'] not in ('needs_outline_review', 'needs_hull_result_review')
            or (options['query'] is not None
                and result['stages']['find_api']['status'] != 'returned')):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
