"""Portable fixture composition tests without any camera, lease or real arm."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

import fixture_entry as api


def write(path, value):
    path.write_text(json.dumps(value))
    return path


@pytest.fixture
def fixture(tmp_path):
    folder = tmp_path/'new-lab-scene'
    folder.mkdir()
    write(folder/'parts.json', dict(parts=[dict(name='shelf', plane_height_m=.25)],
        collision_ready=False, motion_ready=False))
    write(folder/'frame.json', dict(basis_robot_to_level=np.eye(3).tolist(), level_shift=[0,0,0]))
    return write(folder/'fixture.json', dict(completion='parts.json', scene_report='frame.json'))


def decision(camera='camera-at-new-site'):
    return dict(found=True, camera=camera, support_part='shelf',
        centre_pixels=[[.2,.3],[.7,.8]], obstacle_parts=['roof'],
        review='Current images show the shelf opening; overhead geometry is incomplete',
        fixture_correspondence='same', issues=['hidden rear surface'])


class Backend:
    """Synthetic adapter with configurable joint count/frame; never claims hardware validation."""
    def __init__(self, *, up=(0,0,1), joint_count=7, held=(2,6), camera='camera-at-new-site'):
        self.up, self.joints, self.held, self.camera = list(up), joint_count, list(held), camera
        self.calls, self.moves = [], []
        self.missing = []
        self.current_jaw = [.4,.2,.3]

    def runtime(self):
        self.calls.append('runtime')
        return dict(arm='robot-new', profile=dict(pose_preserve_joints=self.held),
            state=dict(q_rad=[0.]*self.joints, gripper_ratio=.6), up_robot=self.up,
            geometry=dict(jaw_point_m=list(self.current_jaw)),
            measured_at_s=20., missing_motion_apis=list(self.missing))

    def manifest(self, path):
        self.calls.append('manifest')
        return dict(cameras={self.camera:dict(image=str(path/'fresh.png'),
                    size=[1200,800], sha256='current-image-hash', metric_usable=True),
                    'rgb-only':dict(image=str(path/'rgb.png'), size=[640,480],
                    sha256='rgb-hash', metric_usable=False, calibration_note='withdrawn')})

    def capture_measure(self, *, output, camera, selector, measurement_reviewer, max_selection_rounds):
        assert camera is None
        self.calls.append('capture')
        captured = dict(stages=dict(move_capture=dict(report=dict(stages=dict(capture=dict(
            report=dict(frames=[dict(observation=str(output/self.camera))])))))))
        chosen = selector(captured)
        assert chosen['camera'] == self.camera
        assert chosen['points']['fixture_centre']['model_plane']['part'] == 'shelf'
        self.current_jaw = [.5,.1,.4]  # feedback differs after deliberation
        measured = dict(
            camera=self.camera, frame_s=10., selections=dict(fixture_centre=dict(
                point_robot_m=[.8,.3,.5])), review_image='annotated-current.png')
        review = measurement_reviewer(measured,chosen,captured)
        assert review['accepted']
        return dict(status='measured', selection=chosen, stages=dict(measurement=dict(result=measured)),
            snapshot=dict(url='http://local/current.png'))

    def describe(self, specification):
        self.calls.append('describe')
        return dict(motion_gate=False, collision_ready=False, poses=[dict(parts=dict(
            roof=dict(underside_minus_tool_top_m=-.02)))])

    def move(self, **options):
        self.calls.append('move')
        self.moves.append(options)
        return dict(status='planned', motion_commanded=False,
            snapshot=dict(url='http://local/plan.png'), motion_outcome_unknown=False)


def run(tmp_path, fixture, backend, **kwargs):
    reasoner = Mock(side_effect=lambda stage,*args: dict(accepted=True,reason='Annotated target correspondence')
                    if stage == 'fixture_centre_review' else decision(backend.camera))
    result = api.fixture_entry(hub_root=tmp_path, arm='robot-new', target='The open shelf',
        output=tmp_path/'attempt', model=fixture, offset_m=.04, duration_s=3.,
        backend=backend, reasoner=reasoner, **kwargs)
    return result, reasoner


@pytest.mark.parametrize('up,joints,held,camera', [
    ((0,0,2),7,(2,6),'ceiling-wide'), ((0,-3,0),5,(4,),'inspection-left'),
    ((1,1,1),6,(),'wrist-rgbd')])
def test_one_call_measures_current_centre_and_runtime_configuration(tmp_path, fixture, up,joints,held,camera):
    backend = Backend(up=up,joint_count=joints,held=held,camera=camera)
    result, reasoner = run(tmp_path,fixture,backend)
    assert result['status'] == 'planned'
    assert not result['motion_commanded']
    assert backend.calls == ['runtime','capture','manifest','runtime','describe','move']
    move = backend.moves[0]
    assert move['level_closing'] == dict(target_point='jaw', held_joints=list(held))
    expected = np.array([.8,.3,.5])+np.array(up)/np.linalg.norm(up)*.04-[.5,.1,.4]
    np.testing.assert_allclose(move['waypoint_deltas'], [expected])
    assert move['camera'] == camera
    assert move['execute'] is False
    # Negative model headroom is visible evidence, not a new motion gate.
    assert result['stages']['current_tool_height']['poses'][0]['parts']['roof']['underside_minus_tool_top_m'] < 0
    context = reasoner.call_args_list[0].args[2]
    assert context['evidence']['cameras']['rgb-only']['metric_usable'] is False
    assert len(reasoner.call_args_list[0].args[1]) == 2
    assert len(reasoner.call_args_list[1].args[1]) == 3
    assert result['stages']['selection']['evidence']['cameras'][camera]['sha256'] == 'current-image-hash'
    assert result['measurement_image'] == 'annotated-current.png'


def test_observation_never_dispatches_and_reports_missing_driver_capability(tmp_path,fixture):
    backend = Backend(joint_count=5,held=(4,))
    backend.missing = ['plan_path','move_path']
    result,_ = run(tmp_path,fixture,backend,mode='observe')
    assert result['status'] == 'observed'
    assert result['stages']['runtime_after_selection']['missing_motion_apis'] == backend.missing
    assert backend.moves == []


def test_unsupported_native_driver_keeps_observation_instead_of_faking_plan(tmp_path,fixture):
    backend = Backend()
    backend.missing = ['plan_path']
    result,_ = run(tmp_path,fixture,backend,mode='execute')
    assert result['status'] == 'hardware_api_unavailable'
    assert result['stages']['observation']['status'] == 'measured'
    assert backend.moves == []


def test_geometry_error_is_not_disguised_as_stock_gripper_or_added_motion_gate(tmp_path,fixture):
    backend = Backend()
    backend.describe = Mock(side_effect=NotImplementedError('custom gripper mesh unavailable'))
    result,_ = run(tmp_path,fixture,backend)
    assert result['stages']['current_tool_height']['status'] == 'description_error'
    assert result['status'] == 'planned'
    assert len(backend.moves) == 1


def test_native_failure_and_unknown_execution_are_never_retried(tmp_path,fixture):
    backend = Backend()
    backend.move = Mock(return_value=dict(status='motion_error',motion_commanded=True,
        motion_outcome_unknown=True))
    result,_ = run(tmp_path,fixture,backend,mode='execute')
    assert result['status'] == 'motion_error'
    assert result['motion_outcome_unknown'] is True
    assert backend.move.call_count == 1
    assert backend.move.call_args.kwargs['execute'] is True


@pytest.mark.parametrize('mode,unknown', [('plan',False),('execute',True)])
def test_dispatch_exception_retains_uncertainty(tmp_path,fixture,mode,unknown):
    backend = Backend()
    backend.move = Mock(side_effect=TimeoutError('native connection lost'))
    result,_ = run(tmp_path,fixture,backend,mode=mode)
    assert result['status'] == 'move_error'
    assert result.get('motion_outcome_unknown',False) == unknown
    assert backend.move.call_count == 1


def test_new_call_does_not_reuse_target_pixels_or_path(tmp_path,fixture):
    backend = Backend()
    result,_ = run(tmp_path,fixture,backend)
    backend.calls.clear()
    other = tmp_path/'other'
    other.mkdir()
    backend.camera = 'moved-camera'
    result2,reasoner = run(other,fixture,backend)
    assert result2['stages']['selection']['decision']['camera'] == 'moved-camera'
    assert reasoner.call_count == 2
    assert 'capture' in backend.calls


def test_retreat_uses_current_jaw_and_rotated_up_then_lifts(tmp_path,fixture):
    backend = Backend(up=(0,1,1))
    result,_ = run(tmp_path,fixture,backend)
    backend.current_jaw = [.8,.4,.7]
    retreat = api.retreat_from_fixture(entry_receipt=result['receipt'], hub_root=tmp_path,
        arm='robot-new',output=tmp_path/'retreat',duration_s=4.,lift_m=.12,
        scene_review='Current images reviewed for horizontal exit',backend=backend)
    route = np.asarray(retreat['route_hypothesis']['waypoint_deltas'])
    up = np.array([0,1,1])/np.sqrt(2)
    assert route[0] @ up == pytest.approx(0.)
    np.testing.assert_allclose(route[1]-route[0],.12*up)
    np.testing.assert_allclose(route[0],[-.3,0,0],atol=1e-12)
    assert backend.moves[-1]['scene_review'].startswith('Current images')
    assert backend.moves[-1]['execute'] is False


def test_model_manifest_resolves_after_directory_move(tmp_path,fixture):
    moved = tmp_path/'copied-model'
    fixture.parent.rename(moved)
    result = api.fixture_files(moved/'fixture.json')
    assert result['completion'] == str(moved/'parts.json')
    assert result['scene_report'] == str(moved/'frame.json')


def test_old_mask_pixels_and_camera_names_do_not_anchor_new_selection(fixture):
    part_file = fixture.parent/'parts.json'
    data = json.loads(part_file.read_text())
    data['parts'][0].update(mask=dict(selection=dict(camera='obsolete-camera',
        points=[[.999,.001]],note='old mistaken underside target')),frame_s=1.)
    write(part_file,data)
    context = api.selection_context('new shelf',api.fixture_files(fixture),{'cameras':{}})
    encoded = json.dumps(context)
    assert 'obsolete-camera' not in encoded and '0.999' not in encoded
    assert context['model']['parts'][0]['plane_height_m'] == .25


def test_other_robot_and_replacement_tool_do_not_get_stock_mesh():
    from model_scene import native_tool_vertices
    for profile in (dict(driver='so101'),dict(tool=dict(gripper='custom wide fingers'))):
        with pytest.raises(NotImplementedError,match='geometry_provider'):
            native_tool_vertices(SimpleNamespace(profile=profile))


def test_native_adapter_serializes_array_state_and_reports_missing_interfaces(monkeypatch):
    adapter = object.__new__(api.HubFixtureBackend)
    adapter.arm = 'different-robot'
    adapter.robot = SimpleNamespace(profile=dict(driver='different',frame=dict(vertical_m=[0,1,0])),
        state=lambda:dict(q_rad=np.arange(5,dtype=np.float32),age_s=np.float32(.1)))
    monkeypatch.setattr(api,'runtime_tool_geometry',Mock(side_effect=NotImplementedError('jaw adapter missing')))
    result = adapter.runtime()
    assert result['state']['q_rad'] == [0,1,2,3,4]
    assert result['missing_motion_apis'] == ['plan_path','move_path']
    assert 'jaw adapter missing' in result['geometry_error']
    json.dumps(result)


def test_unresolved_visual_selection_is_not_dispatched(tmp_path,fixture):
    backend = Backend()
    backend.capture_measure = Mock(return_value=dict(status='needs_selection_review',
        measurement_reviews=[dict(review=dict(accepted=False,reason='Only the front edge is visible'))]))
    result,_ = run(tmp_path,fixture,backend,mode='execute')
    assert result['status'] == 'needs_selection_review'
    assert backend.moves == [] and not result['motion_commanded']


def test_real_review_shape_can_report_no_full_centre_without_empty_polygon_error(tmp_path,fixture):
    # Regression from the real grazing-camera review on 2026-10-29: it provided
    # found:false and empty points as an explicit localization outcome.
    result = dict(receipt=str(tmp_path/'report.json'),stages=dict(selection=dict(
        evidence=dict(cameras={'new':dict(image='current.png')}))))
    reviewer = Mock(return_value=dict(accepted=False,reason='Only lateral extent is visible',
        correction=dict(found=False,centre_pixels=[])))
    report = api._review_centre(dict(review_image='annotated.png'),{}, {},
        reasoner=reviewer,target='Full opening centre',fixture=api.fixture_files(fixture),
        result=result,backend=SimpleNamespace())
    assert report['accepted'] is False and 'selection' not in report
    assert result['stages']['selection_reviews'][0]['correction']['found'] is False


def test_reconstruction_is_composed_not_reimplemented(tmp_path,fixture,monkeypatch):
    backend = Backend()
    def reconstruct(**options):
        target = options['output']
        target.mkdir()
        write(target/'pipeline.json',dict(completion=str(fixture.parent/'parts.json'),
            scene_report=str(fixture.parent/'frame.json')))
        return dict(status='partial', collision_ready=False)
    method = Mock(side_effect=reconstruct)
    monkeypatch.setattr(api,'reconstruct_object',method)
    result = api.fixture_entry(hub_root=tmp_path,arm='robot-new',target='a shelf',
        output=tmp_path/'attempt', reconstruction_options=dict(target='a shelf',scene_root='portable-source'),
        offset_m=.03,duration_s=5,mode='observe',backend=backend,
        reasoner=Mock(side_effect=lambda stage,*args: dict(accepted=True) if stage.endswith('_review') else decision()))
    assert result['status'] == 'observed'
    assert result['stages']['reconstruction']['status'] == 'partial'
    assert method.call_count == 1


def test_readonly_native_path_does_not_read_or_renew_token(monkeypatch):
    import sys
    import move_reviewed
    import types
    calls = []
    hub = types.ModuleType('hub')
    hub.identity = SimpleNamespace(load_token=lambda a: calls.append(('token',a)) or 'own-token')
    hub.leases = SimpleNamespace(renew=lambda a,t:calls.append(('renew',a,t)))
    hub.clearance = SimpleNamespace(check_path=Mock())
    native = SimpleNamespace(Arm=lambda a,token:dict(arm=a,token=token))
    monkeypatch.setitem(sys.modules,'hub',hub)
    monkeypatch.setitem(sys.modules,'hub.motion',native)
    monkeypatch.setitem(sys.modules,'hub.multiview',SimpleNamespace(snapshot_all=Mock()))
    arm,*_ = move_reviewed._path_apis('runtime-root','robot-new',False)
    assert arm['token'] is None and calls == []
    arm,*_ = move_reviewed._path_apis('runtime-root','robot-new',True)
    assert calls == [('token','robot-new'),('renew','robot-new','own-token')]


def test_registered_nonstock_jaw_offset_uses_native_mount_adapter(monkeypatch):
    import sys
    import reviewed_vertical_move as movement
    robot = SimpleNamespace(profile=dict(tool=dict(jaw_point_site_m=[.2,0,0])),
        q=lambda:[0]*7,_fk_pose=lambda q:SimpleNamespace(translation=lambda:np.array([.3,.4,.5]),
        rotation=lambda:SimpleNamespace(as_matrix=lambda:np.array([[0,-1,0],[1,0,0],[0,0,1]]))))
    native = Mock(return_value=dict(point_offset_site_m=[.2,0,0]))
    monkeypatch.setitem(sys.modules,'hub.clearance',SimpleNamespace(jaw_point=lambda a:dict(jaw_point_m=[9,9,9])))
    monkeypatch.setitem(sys.modules,'hub.pointing',SimpleNamespace(level_closing_settings=native))
    result = movement.runtime_tool_geometry(robot)
    np.testing.assert_allclose(result['jaw_point_m'],[.3,.6,.5])
    native.assert_called_once_with(robot,{'target_point':'jaw'})


def test_measurement_review_corrects_wrong_plane_pixels_in_same_capture(tmp_path,monkeypatch):
    import reviewed_vertical_move as movement
    views = dict(frames=[dict(camera='camera-new',observation='exact-exposure')],
                 snapshot=dict(url='current-image'))
    captured = dict(status='captured',stages=dict(move_capture=dict(
        report=dict(stages=dict(capture=dict(report=views))))))
    capture = Mock(return_value=captured)
    measure = Mock(side_effect=lambda **kwargs:dict(camera=kwargs['camera'],
        source_observation=kwargs['observation'],review_image=str(kwargs['output']/'review.png')))
    monkeypatch.setattr(movement,'_capture_event_api',lambda:capture)
    monkeypatch.setattr(movement,'_measurement_api',lambda:measure)
    corrected = dict(camera='camera-new',points=dict(target=[.3,.4]))
    reviewer = Mock(side_effect=[dict(accepted=False,selection=corrected,reason='Marker was below the shelf'),
                                dict(accepted=True,reason='Marker is now on opening centre')])
    result = movement.capture_and_measure(hub_root=tmp_path,output=tmp_path/'observe',arm='robot-new',
        selector=lambda c:dict(camera='camera-new',points=dict(target=[.7,.8])),
        measurement_reviewer=reviewer,max_selection_rounds=3)
    assert result['status'] == 'measured'
    assert capture.call_count == 1 and measure.call_count == 2
    assert all(call.kwargs['observation']=='exact-exposure' for call in measure.call_args_list)
    assert len(result['measurement_reviews']) == 2
    assert result['selection'] == corrected
    assert result['motion_commanded'] is False


@pytest.mark.parametrize('up', [(0,0,1),(0,1,0),(1,1,1)])
def test_custom_tool_geometry_has_same_metric_height_under_frame_rotation(tmp_path,up):
    from scipy.spatial.transform import Rotation
    from model_scene import tool_height_description
    unit = np.array(up)/np.linalg.norm(up)
    rotation,_ = Rotation.align_vectors([unit],[[0,0,1]])
    basis = rotation.as_matrix().T
    scene = write(tmp_path/'scene.json',dict(basis_robot_to_level=basis.tolist(),level_shift=[0,0,.1]))
    completion = write(tmp_path/'completion.json',dict(collision_ready=False,motion_ready=False))
    np.savez(tmp_path/'parts.npz',roof_vertices=np.array([[0,0,.4],[1,1,.5]]))
    # Wide custom housing is higher than fingers: housing top must determine result.
    vertices = rotation.apply([[.1,.2,.2],[.3,.4,.35]])
    provider = Mock(return_value=dict(source='test custom 7-joint robot mesh',opening_ratio=.8,
        poses=[dict(pose='current',vertices_robot_m=vertices)]))
    report = tool_height_description(SimpleNamespace(),completion=completion,scene_report=scene,
        parts=['roof'],geometry_provider=provider)
    assert report['poses'][0]['parts']['roof']['underside_minus_tool_top_m'] == pytest.approx(.15)
    assert report['geometry_source'] == 'test custom 7-joint robot mesh'
    assert report['motion_gate'] is False and report['collision_ready'] is False
