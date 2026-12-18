"""One-call shared multicamera snapshot adapter; validated 2026-10-22.

Uses the hub API; keeps the historical CLI/report format for task callers.

Reuse audit (2026-10-24): multiview-snapshot supplies the actual capture below.
Reviewed move_and_plan_grasp (movement plus grasp planning), grasp-from-above
(localize/approach/review/close), and its make_snapshot (saved-image composition).
Those task compositions can keep calling this compatibility adapter; none needs
another camera implementation. Search and triangulation compose their existing
lower APIs here and do not imply a grasp verdict or robot motion.
"""
import argparse
import json
from pathlib import Path
import sys
import time


def capture_views(*, hub_root, output, arm='arm1', cameras=None, regions=None):
    """Import the existing runtime multicamera snapshot API."""
    sys.path.insert(0, str(hub_root))
    from hub.multiview import snapshot_all
    return snapshot_all(arm=arm, cameras=cameras, output=output, regions=regions)


def _current_grasp_target(hub_root, arm):
    """Read the same public geometry backend used by MCP grasp_target."""
    sys.path.insert(0, str(hub_root))
    from hub.motion import Arm
    from hub.clearance import jaw_point
    robot = Arm(arm)
    return dict(state=robot.state(), geometry=jaw_point(robot), observed_at_s=time.time())


def capture_and_grasp_target(*, hub_root, output, arm, cameras=None, regions=None):
    """Capture all current views, then read current jaw/tip/grasp geometry.

    Reuse audit2026-11-07, directive161: find_api(snapshot_all, grasp_target)
    found no composition. reviewed_vertical_move reads geometry before motion;
    extend this existing read-only capture adapter for observation-only callers.
    Calls capture_views and clearance.jaw_point; no camera or kinematics copy.
    Capture and geometry times remain distinct; their agreement is not a grasp
    verdict. Geometry failure retains the images and does not trigger a retry.
    """
    started = time.monotonic()
    output = Path(output)
    captured = capture_views(hub_root=hub_root, output=output, arm=arm,
                             cameras=cameras, regions=regions)
    result = dict(kind='capture_and_grasp_target', motion_commanded=False,
                  status='needs_image_review', capture=captured,
                  snapshot=captured.get('snapshot'), receipt=str(output/'capture_grasp.json'))
    try:
        result['grasp_target'] = dict(status='returned', **_current_grasp_target(hub_root, arm))
    except Exception as exc:
        result.update(status='geometry_error',
                      grasp_target=dict(status='error', error=f'{type(exc).__name__}: {exc}'))
    result['elapsed_s'] = time.monotonic()-started
    temporary = output/'capture_grasp.json.tmp'
    temporary.write_text(json.dumps(result, indent=2)+'\n')
    temporary.replace(output/'capture_grasp.json')
    return result


def _triangulator():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'cap/cap_rotation'))
    from triangulate_reviewed_point import triangulate_reviewed_point
    return triangulate_reviewed_point


def capture_and_triangulate(*, hub_root, output, selections, measurement_output=None,
                            arm='arm1', ray_tolerance_m=.005, max_frame_age_s=5.,
                            max_frame_span_s=.5, max_condition_number=100.):
    """Capture current arm/views, then measure reviewed points in those exact frames.

    No robot motion, stored poses, or automatic landmark identity claims. Inspect
    the returned marked images before using a geometrically consistent candidate.
    First physical validation is recorded separately from offline tests.
    """
    output = Path(output).resolve()
    measurement_output = Path(measurement_output).resolve() if measurement_output else output/'measurement'
    if output.exists() or measurement_output.exists():
        raise FileExistsError('New capture and measurement output directories required')
    if output == measurement_output or measurement_output in output.parents:
        raise ValueError('Measurement output must not contain capture output')
    measure = _triangulator()
    spec = json.loads(Path(selections).read_text())
    if len(spec.get('cameras', {})) < 2:
        raise ValueError('At least two reviewed camera selections required')
    started = time.monotonic()
    result = dict(kind='capture_and_triangulate', status='started', motion_commanded=False,
                  stages={}, receipt=str(output/'composition.json'))
    stage = 'capture'
    try:
        tick = time.monotonic()
        captured = capture_views(hub_root=hub_root, arm=arm, output=output)
        result['stages'][stage] = dict(status='captured', report=captured, elapsed_s=time.monotonic()-tick)
        if captured.get('stationary') is not True:
            raise ValueError('Arm moved during capture; measurement withheld')
        stage = 'triangulation'
        tick = time.monotonic()
        measured = measure(hub_root=hub_root, selections=selections, output=measurement_output,
            capture_report=output/'report.json', ray_tolerance_m=ray_tolerance_m,
            max_frame_age_s=max_frame_age_s, max_frame_span_s=max_frame_span_s,
            max_condition_number=max_condition_number)
        result['stages'][stage] = dict(status='candidate' if measured['usable_candidate'] else 'rejected',
                                      report=measured, elapsed_s=time.monotonic()-tick)
        result['status'] = 'needs_image_review' if measured['usable_candidate'] else 'rejected'
    except Exception as exc:
        result['status'] = stage+'_error'
        result['stages'].setdefault(stage, {})['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        result['elapsed_s'] = time.monotonic()-started
        if output.is_dir():
            temporary = output/'composition.json.tmp'
            temporary.write_text(json.dumps(result, indent=2)+'\n')
            temporary.replace(output/'composition.json')
    return result


def _catalog_search(hub_root):
    """Import the implementation behind MCP find_api; never dispatch its hits."""
    sys.path.insert(0, str(hub_root))
    from hub.apis import search
    return search


def capture_and_find_api(*, hub_root, output, query, limit=7, arm='arm1',
                         selections=None, cameras=None, regions=None,
                         measurement_output=None, ray_tolerance_m=.005,
                         max_frame_age_s=5., max_frame_span_s=.5,
                         max_condition_number=100., search_first=False):
    """Compose catalog search and current capture in either order; one receipt.

    Added 2026-10-24. Reuses the existing capture/triangulation APIs and hub
    catalog. Search is read-only and cannot approve an image, grasp, or move.
    Search failures preserve capture evidence; no stage retries.
    Reuse audit: find_api found no search-before-snapshot composition. The
    existing capture-first adapter is extended with search_first rather than
    duplicating catalog or camera code. Search-first stores capture in views/.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError('Current nonempty catalog query required')
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError('Positive integer search limit required')
    if selections is not None and (cameras is not None or regions is not None):
        raise ValueError('Combined measurement uses all runtime views')
    output = Path(output).resolve()
    if output.exists():
        raise FileExistsError('New capture output required; never replay')
    started = time.monotonic()
    result = dict(kind='capture_and_find_api', status='started', motion_commanded=False,
        stages={}, search_first=search_first, receipt=str(output/'capture_search.json'))

    def save():
        output.mkdir(parents=True, exist_ok=True)
        result['elapsed_s'] = time.monotonic()-started
        temp = output/'capture_search.json.tmp'
        temp.write_text(json.dumps(result, indent=2)+'\n')
        temp.replace(output/'capture_search.json')

    def find():
        result['stages']['find_api'] = dict(status='running', query=query, limit=limit)
        save()
        tick = time.monotonic()
        try:
            found = _catalog_search(hub_root)(query=query, limit=limit)
            result['stages']['find_api'].update(status='returned', result=found)
        except Exception as exc:
            result['stages']['find_api'].update(status='error', error=f'{type(exc).__name__}: {exc}')
        finally:
            result['stages']['find_api']['elapsed_s'] = time.monotonic()-tick
            save()

    if search_first:
        find()
    capture_output = output/'views' if search_first else output
    tick = time.monotonic()
    try:
        if selections is None:
            captured = capture_views(hub_root=hub_root, output=capture_output, arm=arm,
                                     cameras=cameras, regions=regions)
            status = 'needs_image_review' if captured.get('stationary') else 'capture_unstable'
        else:
            captured = capture_and_triangulate(hub_root=hub_root, output=capture_output,
                arm=arm, selections=selections, measurement_output=measurement_output,
                ray_tolerance_m=ray_tolerance_m, max_frame_age_s=max_frame_age_s,
                max_frame_span_s=max_frame_span_s, max_condition_number=max_condition_number)
            status = captured['status']
        result['stages']['capture'] = dict(status=status, report=captured)
        result['status'] = status
    except Exception as exc:
        result['status'] = 'capture_error'
        result['stages']['capture'] = dict(status='error', error=f'{type(exc).__name__}: {exc}')
        partial = capture_output/'report.json'
        if partial.is_file():
            try: result['stages']['capture']['partial_report'] = json.loads(partial.read_text())
            except (OSError, ValueError) as error: result['stages']['capture']['receipt_error'] = str(error)
    result['stages']['capture']['elapsed_s'] = time.monotonic()-tick
    save()
    if not search_first:
        find()
    return result


def capture_and_mark_event(*, hub_root, output, reviewer=None, review=None,
                           resume=False, agent=None, **capture_options):
    """Capture/search, review actual images and record an event in one receipt.

    Reuse audit2026-10-25: find_api found no capture_views/mark_event composition.
    Extend move_reviewed's existing durable event flow with capture_only; it
    imports this module's capture/search functions and the existing mark backend.
    reviewer(result) returns views (snapshot.source), kind or null, note, optional
    task/observed_at_s. Resume records only that review, never another capture.
    No event or grasp outcome is inferred from state, aperture or a test fixture.

    Reuse audit2026-11-07, directive162: find_api for inspect_image_region plus
    mark_event found no exact-name composition; broader capture/event search
    found this existing function. Pass regions={camera:[u0,v0,u1,v1]} to obtain
    fresh native detail crops before review/event recording, replacing the
    archival crop followed by a separate MCP call. snapshot_all owns cropping,
    live arm/aperture measurement and image links; no second crop/event API.
    """
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'carry/bottle_to_front'))
    from move_reviewed import move_capture_and_mark_event
    return move_capture_and_mark_event(hub_root=hub_root, output=output,
        reviewer=reviewer, review=review, resume=resume, agent=agent,
        capture_only=True, **capture_options)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--arm', default='arm1')
    parser.add_argument('--cameras', nargs='+')
    parser.add_argument('--regions', type=Path, help='Normalized raw-image detail boxes by camera')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--tool-geometry', action='store_true',
                        help='Compose basic snapshot with current public jaw/tip geometry; save capture_grasp.json')
    parser.add_argument('--selections', type=Path, help='Compose capture with reviewed landmark triangulation')
    parser.add_argument('--measurement-output', type=Path)
    parser.add_argument('--ray-tolerance-m', type=float, default=.005)
    parser.add_argument('--max-frame-age-s', type=float, default=5.)
    parser.add_argument('--max-frame-span-s', type=float, default=.5)
    parser.add_argument('--max-condition-number', type=float, default=100.)
    parser.add_argument('--find-api-query', help='Compose catalog search and capture into capture_search.json; --search-first controls order')
    parser.add_argument('--find-api-limit', type=int, default=7)
    parser.add_argument('--search-first',action='store_true',help='Search before fresh snapshot in the same composition')
    parser.add_argument('--review-event', action='store_true',
                        help='Capture then wait for actual event-review.json; agent review, not operator permission')
    parser.add_argument('--resume-event', type=Path,
                        help='Resume only event recording from this exact-image review JSON')
    args = parser.parse_args()
    if args.tool_geometry:
        if args.selections or args.find_api_query or args.review_event or args.resume_event:
            parser.error('--tool-geometry selects the basic capture/geometry composition')
        result = capture_and_grasp_target(hub_root=args.hub_root, output=args.output,
            arm=args.arm, cameras=args.cameras,
            regions=json.loads(args.regions.read_text()) if args.regions else None)
        print(json.dumps(result))
        return
    del args.tool_geometry
    if args.resume_event or args.review_event:
        if args.selections:
            parser.error('Event composition currently accepts capture/search, not triangulation')
        if args.resume_event:
            result = capture_and_mark_event(hub_root=args.hub_root, output=args.output,
                resume=True, review=json.loads(args.resume_event.read_text()))
        else:
            def reviewer(report):
                views = report['stages']['move_capture']['report']['stages']['capture']['report']
                selection = args.output.resolve()/'event-review.json'
                request = dict(selection_file=str(selection), views=views['snapshot']['source'],
                    snapshot=views['snapshot'], instruction='Review these actual images; supply views, kind (native kind or null), note, optional task and observed_at_s. No movement is authorized.')
                (args.output/'event-request.json').write_text(json.dumps(request, indent=2)+'\n')
                print(json.dumps(request), flush=True)
                while not selection.is_file():
                    time.sleep(.25)
                return json.loads(selection.read_text())
            result = capture_and_mark_event(hub_root=args.hub_root, output=args.output,
                arm=args.arm, cameras=args.cameras, query=args.find_api_query,
                limit=args.find_api_limit, regions=json.loads(args.regions.read_text()) if args.regions else None,
                reviewer=reviewer)
        print(json.dumps(result))
        if result['status'] != 'reviewed':
            raise SystemExit(1)
        return
    del args.resume_event, args.review_event
    if args.find_api_query is not None:
        values = vars(args)
        values['query'] = values.pop('find_api_query')
        values['limit'] = values.pop('find_api_limit')
        if values['regions'] is not None:
            values['regions'] = json.loads(values['regions'].read_text())
        result = capture_and_find_api(**values)
        print(json.dumps(result))
        if result['status'].endswith('_error') or result['stages']['find_api']['status'] == 'error':
            raise SystemExit(1)
        return
    del args.find_api_query, args.find_api_limit
    if args.search_first:
        parser.error('--search-first requires --find-api-query')
    del args.search_first
    if args.selections:
        if args.cameras or args.regions:
            parser.error('Combined measurement captures all runtime views; omit cameras/regions')
        values = vars(args); values.pop('cameras'); values.pop('regions')
        result = capture_and_triangulate(**values)
    else:
        result = capture_views(hub_root=args.hub_root, arm=args.arm, cameras=args.cameras, output=args.output,
            regions=json.loads(args.regions.read_text()) if args.regions else None)
    print(json.dumps(result))
    if args.selections and result['status'].endswith('_error'):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
