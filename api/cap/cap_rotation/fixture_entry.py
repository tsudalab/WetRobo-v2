"""Observe, centre, describe and approach a fixture through existing APIs.

Reuse audit 2026-10-29: find_api searched capture_and_measure plus
reviewed_vertical_move, runtime-tool-reference-approach, fixture replay and
reconstruct-3d-scene. Those implement the lower steps; this is their portable
orchestration in the existing reviewed-vertical-move skill, not a new planner.
Selection calls the existing read-only scene reasoner; measurement, native
planning, execution, event review, capture and lease handling stay below it.
The public Python entry remains reviewed_vertical_move.approach_fixture.
The existing move entry lacked current-image camera/centre selection and a
hardware capability report; fixture replay instead assumes a recorded pose,
and grasp_from_above adds closing/contact phases not requested here.

No arm name, camera name, joint number, pixel, pose or model path is a default.
The task supplies the desired jaw-to-surface offset and duration. This is an
empty-tool approach, not contact placement or payload-clearance certification.
Hardware adapters may implement the Backend methods below without changing
task logic. Physical qualification and offline adapter tests are distinct.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import numpy as np

EXPERIMENTS = Path(__file__).resolve().parents[2]
for folder in ('cap/cap_rotation', 'carry/bottle_to_front', 'microscope/microscope_free_space'):
    path = str(EXPERIMENTS/folder)
    if path not in sys.path:
        sys.path.insert(0, path)

from reviewed_vertical_move import (capture_and_measure, reviewed_vertical_move,
                                    runtime_tool_geometry, save)
from measure_scene import relative_point_delta, reproject_robot_points
from model_scene import tool_height_description
from object_pipeline import image_manifest, reconstruct_object
from scene_reasoner import ClaudeSceneReasoner


def read(path):
    return json.loads(Path(path).read_text())


def json_values(value):
    """Normalize native numeric state types without changing their values."""
    if isinstance(value, (np.ndarray, np.generic)):
        return value.tolist()
    if isinstance(value, dict):
        return {key:json_values(item) for key,item in value.items()}
    if isinstance(value, (tuple, list)):
        return [json_values(item) for item in value]
    return value


def fixture_files(model):
    """Resolve a reconstruction receipt or a portable, relative-path manifest."""
    source = Path(model).resolve()
    data = read(source)
    if 'artifacts' in data:
        geometry = Path(data['artifacts']['geometry'])
        geometry = geometry if geometry.is_absolute() else source.parent/geometry
        completion, scene = geometry.parent/'completion.json', geometry.parent.parent/'report.json'
    else:
        completion, scene = (Path(data[key]) for key in ('completion', 'scene_report'))
        completion = completion if completion.is_absolute() else source.parent/completion
        scene = scene if scene.is_absolute() else source.parent/scene
    return dict(completion=str(completion.resolve(strict=True)),
                scene_report=str(scene.resolve(strict=True)), source=str(source))


def runtime_settings(runtime):
    """Normalize measured up and use the profile's own held joints, of any count."""
    up = np.asarray(runtime['up_robot'], float)
    if up.shape != (3,) or not np.isfinite(up).all() or np.linalg.norm(up) == 0:
        raise ValueError('Hardware adapter must supply a measured vertical vector')
    return dict(up=(up/np.linalg.norm(up)).tolist(), level_closing=dict(
        target_point='jaw', held_joints=list(runtime['profile'].get('pose_preserve_joints', []))))


def centre_selection(decision, fixture):
    """Translate current-image evidence to the existing model-plane measurement."""
    pixels = np.asarray(decision['centre_pixels'], float)
    if (pixels.ndim != 2 or pixels.shape[1] != 2 or len(pixels) < 2 or
            not np.isfinite(pixels).all() or np.any((pixels < 0) | (pixels > 1))):
        raise ValueError('Use two opposite boundary points or an ordered polygon, normalized to the source image')
    plane = {k: fixture[k] for k in ('completion', 'scene_report')}
    plane['part'] = decision['support_part']
    return dict(camera=decision['camera'], points=dict(fixture_centre=dict(
        centre_pixels=pixels.tolist(), model_plane=plane)), review=decision)


def centre_delta(measured, runtime, offset_m):
    """Delegate reference-to-centre arithmetic; the requested gap is a hypothesis."""
    data = dict(measured, selections=dict(measured['selections']))
    data['selections']['current_jaw'] = dict(point_robot_m=runtime['geometry']['jaw_point_m'])
    return relative_point_delta(data, target='fixture_centre', references=['current_jaw'],
        up=runtime_settings(runtime)['up'], target_offset_m=offset_m,
        fraction=1., vertical_only=False)


def retreat_waypoints(entry_start, current_jaw, up, lift_m):
    """Exit toward this attempt's measured entrance before an optional rise.

    Deltas share the current jaw origin, as required by the native path API.
    This is a route hypothesis; an entrance point is not a proven clear volume.
    No historical joint trajectory or approach pose is replayed.
    """
    up = np.asarray(up, float)
    up = up/np.linalg.norm(up)
    delta = np.asarray(entry_start, float)-np.asarray(current_jaw, float)
    horizontal = delta-up*float(delta @ up)
    points = [horizontal.tolist()]
    if lift_m != 0:
        points.append((horizontal+up*lift_m).tolist())
    return points


class HubFixtureBackend:
    """Native hub adapter; unsupported drivers report their actual missing APIs.

    A different backend supplies runtime/capture_measure/manifest/describe/move.
    runtime returns profile, state, up_robot, geometry and missing_motion_apis.
    geometry_provider, if supplied, follows model_scene.native_tool_vertices.
    The default tool mesh is the hub's stock Piper mesh, explicitly labelled.
    """
    def __init__(self, hub_root, arm, *, geometry_provider=None):
        sys.path.insert(0, str(hub_root))
        from hub.motion import Arm
        self.hub_root, self.arm = str(hub_root), arm
        self.robot = Arm(arm)
        self.geometry_provider = geometry_provider

    def runtime(self):
        robot = self.robot
        state = robot.state()
        profile = robot.profile
        up = profile.get('frame', {}).get('vertical_m')
        result = dict(arm=self.arm, profile=profile, state=state, up_robot=up,
            measured_at_s=time.time(), driver=profile.get('driver', 'piper'),
            missing_motion_apis=[name for name in ('plan_path', 'move_path')
                                 if not callable(getattr(robot, name, None))])
        try:
            result['geometry'] = runtime_tool_geometry(robot)
        except Exception as exc:
            result['geometry_error'] = f'{type(exc).__name__}: {exc}'
        return json_values(result)

    def capture_measure(self, **options):
        return capture_and_measure(hub_root=self.hub_root, arm=self.arm, **options)

    def manifest(self, capture):
        return image_manifest(Path(capture), self.hub_root)

    def describe(self, specification, **options):
        return tool_height_description(self.robot, geometry_provider=self.geometry_provider,
                                       **specification, **options)

    def project(self, measured, captured, output):
        views = captured['stages']['move_capture']['report']['stages']['capture']['report']
        return reproject_robot_points(hub_root=self.hub_root,
            capture_report=views['snapshot']['source'], output=output,
            points={'fixture_centre':measured['selections']['fixture_centre']['point_robot_m']})

    def move(self, **options):
        fixture = dict(options['fixture_model'])
        if self.geometry_provider is not None:
            fixture['geometry_provider'] = self.geometry_provider
        return reviewed_vertical_move(hub_root=self.hub_root, arm=self.arm,
            **dict(options, fixture_model=fixture))


def fixture_semantics(fixture):
    """Expose model identity/metric provenance without anchoring to old pixels.

    Archived SAM boxes and annotations belong to another exposure. Supplying
    those to a new visual selector caused the real 2026-10-29 underside mistake.
    Keep that evidence in the model record, not the current-selection prompt.
    """
    completed = read(fixture['completion'])
    keys = ('name', 'label', 'role', 'plane_height_m', 'confidence_status',
            'inferred_visual_only', 'metric_provenance')
    return dict(parts=[{key:part[key] for key in keys if key in part}
                       for part in completed['parts']],
        motion_ready=completed.get('motion_ready', False),
        collision_ready=completed.get('collision_ready', False))


def selection_context(target, fixture, manifest):
    """Give the visual reasoner actual parts/views, not bench-specific names."""
    return dict(task=target, evidence=manifest, model=fixture_semantics(fixture),
        instructions=[
            'Inspect every actual image. Identify the requested fixture and its usable opening.',
            'Choose a metric_usable camera that shows its boundaries; other RGB views can help identify them.',
            'Choose an existing support part with plane_height_m. Return two opposite boundaries or an ordered polygon of the usable opening, not the whole microscope body.',
            'centre_pixels use normalized coordinates in that camera\'s unrotated original image. Include ONLY boundary points: do not prepend or append a centre point.',
            'A bounding box can include a side wall or mechanisms below the surface. Use actual on-plane boundary points; for an edge-on view choose two visible opposite edges, not a rectangle extending below them.',
            'Name existing model parts above/beside the whole hand, including housing and fingers.',
            'Report correspondence to the saved model, occlusion, holes and uncertain dimensions. A centre over a hole is not solid support.',
            'No collision-free or empty-gripper claim from joint state alone; report what the images show.'
        ], response_schema=dict(found='boolean', camera='current camera name',
            support_part='existing plane part name', centre_pixels='[[u,v],...] normalized',
            obstacle_parts=['existing part names'], review='visible evidence and proposed approach',
            fixture_correspondence='same / changed / uncertain', issues=['uncertainties']))


def _choose(captured, backend, reasoner, target, fixture, result):
    views = captured['stages']['move_capture']['report']['stages']['capture']['report']
    capture = Path(views['frames'][0]['observation']).parent
    manifest = backend.manifest(capture)
    images = [row['image'] for row in manifest['cameras'].values()]
    decision = reasoner('fixture_centre', images, selection_context(target, fixture, manifest))
    result['stages']['selection'] = dict(decision=decision, evidence=manifest)
    save(result['receipt'], result)
    if decision.get('found') is not True:
        raise ValueError('Target not identified in the current images; see selection evidence')
    return centre_selection(decision, fixture)


def _review_centre(measured, selection, captured, *, reasoner, target, fixture, result, backend):
    """Review the actual projected marker; corrections use the same exposure."""
    manifest = result['stages']['selection']['evidence']
    images = [row['image'] for row in manifest['cameras'].values()]+[measured['review_image']]
    projections = None
    if callable(getattr(backend, 'project', None)):
        index = len(result['stages'].get('selection_reviews', []))
        projections = backend.project(measured, captured, Path(result['receipt']).parent/f'projection-{index}')
        images += [row['image'] for row in projections['cameras'].values() if row.get('image')]
        result['stages'].setdefault('projections', []).append(projections)
    review = reasoner('fixture_centre_review', images, dict(task=target,
        selected=selection, measurement=measured, fixture=fixture_semantics(fixture),
        evidence=manifest, annotated_image=measured['review_image'], reprojections=projections,
        instructions=[
            'Inspect the last, annotated image and all raw views. Verify where the red computed centre ACTUALLY lies.',
            'Is it at the requested surface/opening centre, or on mechanisms underneath, a side wall, shadow or foreground robot?',
            'Verify the full requested centre, not just the midpoint of a front edge. If depth extent is unknown, do not accept a lateral-only centre as a surface/opening centre.',
            'The blue polygon represents selected rays, not proof that those pixels belong to the target plane.',
            'Reprojected marker images show the SAME 3D target in other accepted cameras. Use them to resolve grazing-view ambiguity; an unavailable projection carries no metric evidence.',
            'A marker on an unrelated robot or outside the visible target silhouette is a correspondence problem. Do not explain it away as occlusion unless the current images establish that the requested centre is actually hidden there.',
            'Reject a bounding box enclosing parts below the target surface. Correct with real visible on-plane edges or two opposite boundary points.',
            'Every centre_pixels entry must be a boundary point. A centre point mixed into a polygon is an incorrect selection: remove it in the correction.',
            'If wrong, return a complete corrected selection using the same normalized, unrotated image coordinates. Do not edit metric coordinates or invent calibration.',
            'Keep uncertainty explicit. Accepted refers only to visual target correspondence, never collision clearance or support.'
        ], response_schema=dict(accepted='boolean', reason='evidence from annotated and raw images',
            correction='if needed, complete original selection schema: found, camera, support_part, centre_pixels, obstacle_parts, review, fixture_correspondence, issues')))
    result['stages'].setdefault('selection_reviews', []).append(review)
    save(result['receipt'], result)
    if review.get('accepted') is not True and review.get('correction'):
        decision = review['correction']
        if decision.get('found') is not True:
            return review
        result['stages']['selection']['decision'] = decision
        return dict(review, selection=centre_selection(decision, fixture))
    return review


def _motion_options(runtime, selection, fixture, *, output, duration_s, execute,
                    waypoint_deltas, keep_level, tool_axis=None):
    specification = {k: fixture[k] for k in ('completion', 'scene_report')}
    specification['parts'] = list(dict.fromkeys(selection['obstacle_parts']))
    result = dict(output=str(output), camera=selection['camera'],
        waypoint_deltas=waypoint_deltas, duration_s=duration_s,
        motion_phase='empty_free', scene_review=selection['review'], execute=execute,
        fixture_model=specification)
    if keep_level:
        result['level_closing'] = runtime_settings(runtime)['level_closing']
    else:
        # Jaw and flange deltas coincide for the preserved full orientation.
        result['preserve_rotation'] = True
    if tool_axis is not None:
        if not keep_level:
            raise ValueError('An explicit tool axis is incompatible with preserved full rotation')
        result['tool_axis'] = list(tool_axis)
    return result


def _run_motion(result, backend, options):
    """Retain the native verdict, including unknown outcomes; never retry a move."""
    result['dispatch_requested'] = bool(options['execute'])
    result['status'] = 'motion_inflight' if options['execute'] else 'planning'
    save(result['receipt'], result)
    moved = backend.move(**options)
    result['stages']['move'] = moved
    result.update(status=moved['status'], motion_commanded=moved.get('motion_commanded', False),
        motion_outcome_unknown=moved.get('motion_outcome_unknown', False))
    if moved.get('snapshot'):
        result['snapshot'] = moved['snapshot']
    return moved


def fixture_entry(*, hub_root, arm, target, output, model=None, reconstruction_options=None,
                  offset_m, duration_s, mode='plan', keep_level=True,
                  tool_axis=None, reasoner=None, backend=None, max_selection_rounds=3,
                  reference=None, reference_backend=None, fallback=None):
    """One current-scene attempt: model -> select -> measure -> describe -> move.

    mode='observe' is measurement only; 'plan' calls native planning without a
    lease; 'execute' uses the caller's own existing lease. Each call captures
    fresh evidence. A new lab supplies its own model or reconstruction options,
    never copies a robot-frame model from another bench. See portability.md.
    """
    if reference is not None:
        scripts = Path(__file__).resolve().parents[2]/'move/reach-reviewed-fixture-pose/scripts'
        sys.path.insert(0,str(scripts))
        from reach_reference import reach_cached_fixture
        # A displaced saved model is not a valid fallback. Reconstruct from a
        # fresh capture, or use the caller's current-geometry fallback adapter.
        refresh = fallback
        if refresh is None and reconstruction_options is not None:
            def refresh(context):
                fresh_options = dict(reconstruction_options)
                fresh_options.pop('capture',None)
                return fixture_entry(hub_root=hub_root,arm=arm,target=target,
                    output=context['output'],reconstruction_options=fresh_options,
                    offset_m=offset_m,duration_s=duration_s,mode=mode,keep_level=keep_level,
                    tool_axis=tool_axis,reasoner=reasoner,backend=backend,
                    max_selection_rounds=max_selection_rounds)
        return reach_cached_fixture(hub_root=hub_root,arm=arm,target=target,
            reference=reference,output=output,duration_s=duration_s,mode=mode,
            fallback=refresh,backend=reference_backend)
    if mode not in ('observe', 'plan', 'execute'):
        raise ValueError('mode must be observe, plan or execute')
    if (model is None) == (reconstruction_options is None):
        raise ValueError('Supply model or reconstruction_options')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = dict(kind='fixture_entry', schema_version=1, arm=arm, target=target,
        status='preparing', mode=mode, motion_commanded=False, stages={},
        receipt=str(output/'report.json'), started_s=time.time(),
        task_hypothesis=dict(jaw_offset_m=offset_m, duration_s=duration_s, keep_level=keep_level))
    started = time.monotonic()
    stage = 'setup'
    try:
        backend = backend or HubFixtureBackend(hub_root, arm)
        reasoner = reasoner or ClaudeSceneReasoner(hub_root, output/'reasoning')
        result['stages']['runtime_before'] = backend.runtime()
        save(result['receipt'], result)
        if reconstruction_options is not None:
            stage = 'reconstruction'
            options = dict(reconstruction_options)
            options.update(hub_root=hub_root, arm=arm, output=output/'reconstruction')
            scene = reconstruct_object(**options)
            result['stages'][stage] = scene
            model = output/'reconstruction/pipeline.json'
        fixture = fixture_files(model)
        result['fixture'] = fixture
        stage = 'observation'
        observed = backend.capture_measure(output=output/'observation', camera=None,
            selector=lambda capture: _choose(capture, backend, reasoner, target, fixture, result),
            measurement_reviewer=lambda measured, selection, captured: _review_centre(
                measured, selection, captured, reasoner=reasoner, target=target, fixture=fixture, result=result, backend=backend),
            max_selection_rounds=max_selection_rounds)
        result['stages'][stage] = observed
        if observed['status'] != 'measured':
            result['status'] = observed['status']
            return result
        selection = observed.get('selection', {}).get('review') or result['stages']['selection']['decision']
        result['stages']['selection']['decision'] = selection
        measured = observed['stages']['measurement']['result']
        result['snapshot'] = observed.get('snapshot')
        result['measurement_image'] = measured.get('image_url') or measured.get('review_image')
        stage = 'runtime_after_selection'
        runtime = backend.runtime()
        result['stages'][stage] = runtime
        specification = {k: fixture[k] for k in ('completion', 'scene_report')}
        specification['parts'] = list(dict.fromkeys(selection['obstacle_parts']))
        try:
            result['stages']['current_tool_height'] = backend.describe(specification)
        except Exception as exc:
            result['stages']['current_tool_height'] = dict(status='description_error',
                error=f'{type(exc).__name__}: {exc}', motion_gate=False)
        if runtime.get('geometry') and runtime.get('up_robot') is not None:
            derived = centre_delta(measured, runtime, offset_m)
            result['stages']['relative_target'] = derived
            result['entry_start'] = dict(jaw_point_m=runtime['geometry']['jaw_point_m'],
                                        measured_at_s=runtime['measured_at_s'])
        result['status'] = 'observed'
        if mode == 'observe':
            return result
        missing = list(runtime.get('missing_motion_apis', []))
        if not runtime.get('geometry'):
            missing.append('current jaw geometry')
        if runtime.get('up_robot') is None:
            missing.append('measured frame vertical')
        if missing:
            result.update(status='hardware_api_unavailable', missing_motion_apis=missing)
            return result
        stage = 'move'
        options = _motion_options(runtime, selection, fixture, output=output/'move',
            duration_s=duration_s, execute=mode == 'execute', waypoint_deltas=[derived['delta_m']],
            keep_level=keep_level, tool_axis=tool_axis)
        _run_motion(result, backend, options)
    except Exception as exc:
        result.update(status=stage+'_error', error=f'{type(exc).__name__}: {exc}')
        if result.get('dispatch_requested') and 'move' not in result['stages']:
            result['motion_outcome_unknown'] = True
    finally:
        result['elapsed_s'] = time.monotonic()-started
        save(result['receipt'], result)
    return result


def retreat_from_fixture(*, entry_receipt, hub_root, arm, output, duration_s,
                         lift_m, scene_review, execute=False, backend=None):
    """Plan/execute current-jaw withdrawal toward this attempt's entrance.

    scene_review is current evidence, not the entry's old approval. The receipt
    supplies only the measured entrance and model identity. The native executor
    handles lease/stop/path policy; no automatic retreat or retry is scheduled.
    """
    entry = read(entry_receipt)
    if entry['kind'] != 'fixture_entry' or entry['arm'] != arm:
        raise ValueError('Entry receipt must identify this arm and operation')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    result = dict(kind='fixture_retreat', arm=arm, receipt=str(output/'report.json'),
        source=str(Path(entry_receipt).resolve()), motion_commanded=False, stages={})
    try:
        backend = backend or HubFixtureBackend(hub_root, arm)
        runtime = backend.runtime()
        result['stages']['runtime'] = runtime
        route = retreat_waypoints(entry['entry_start']['jaw_point_m'],
            runtime['geometry']['jaw_point_m'], runtime_settings(runtime)['up'], lift_m)
        selection = dict(entry['stages']['selection']['decision'], review=scene_review)
        options = _motion_options(runtime, selection, entry['fixture'], output=output/'move',
            duration_s=duration_s, execute=execute, waypoint_deltas=route,
            keep_level=entry['task_hypothesis']['keep_level'])
        result['route_hypothesis'] = dict(waypoint_deltas=route, lift_m=lift_m,
            interpretation='Current-height withdrawal toward measured entrance, then optional rise; inspect the overhead footprint')
        _run_motion(result, backend, options)
    except Exception as exc:
        result.update(status='retreat_error', error=f'{type(exc).__name__}: {exc}')
        if result.get('dispatch_requested') and 'move' not in result['stages']:
            result['motion_outcome_unknown'] = True
    finally:
        save(result['receipt'], result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root', type=Path, required=True)
    parser.add_argument('--arm', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--target')
    parser.add_argument('--model', type=Path)
    parser.add_argument('--reconstruction-options', type=Path)
    parser.add_argument('--offset-m', type=float)
    parser.add_argument('--duration-s', type=float, required=True)
    parser.add_argument('--mode', choices=('observe', 'plan', 'execute'), default='plan')
    parser.add_argument('--preserve-rotation', action='store_true')
    parser.add_argument('--tool-axis', type=float, nargs=3)
    parser.add_argument('--max-selection-rounds', type=int, default=3)
    parser.add_argument('--reference',type=Path,help='Local image-reviewed successful entry; quick comparison then one native path')
    parser.add_argument('--retreat-from', type=Path)
    parser.add_argument('--lift-m', type=float)
    parser.add_argument('--scene-review')
    args = parser.parse_args()
    common = dict(hub_root=args.hub_root, arm=args.arm, output=args.output, duration_s=args.duration_s)
    if args.retreat_from:
        if args.lift_m is None or not args.scene_review or args.mode == 'observe':
            parser.error('Retreat requires lift-m, current scene-review and plan/execute mode')
        result = retreat_from_fixture(**common, entry_receipt=args.retreat_from,
            lift_m=args.lift_m, scene_review=args.scene_review, execute=args.mode == 'execute')
    else:
        if args.offset_m is None or not args.target:
            parser.error('Entry requires target and offset-m')
        result = fixture_entry(**common, target=args.target, model=args.model,
            reconstruction_options=read(args.reconstruction_options) if args.reconstruction_options else None,
            offset_m=args.offset_m, mode=args.mode, keep_level=not args.preserve_rotation,
            tool_axis=args.tool_axis, max_selection_rounds=args.max_selection_rounds,
            reference=args.reference)
    print(json.dumps({k: result[k] for k in ('status', 'receipt', 'motion_commanded')}, indent=2))
    return 0 if result['status'] in ('observed', 'planned', 'needs_image_review','reference_reusable') else 1


if __name__ == '__main__':
    raise SystemExit(main())
