"""Robot-free registration, image routing and one-dispatch regression tests."""
import copy
import json
from pathlib import Path
import sys
from unittest.mock import Mock

import cv2
import numpy as np
import pytest

sys.path.insert(0,str(Path(__file__).parent))
import reach_reference as api
from audit_fixture_pose import compare_fixture_observations


BOXES = [dict(name='support',box=[.2,.45,.4,.7]),
         dict(name='overhead',box=[.55,.12,.8,.35])]


def observation(path, image, camera='local-camera'):
    path.mkdir(parents=True)
    (path/'report.json').write_text(json.dumps(dict(camera=camera,rotation_cw_deg=0)))
    cv2.imwrite(str(path/'raw.png'),image)
    np.savez(path/'frame.npz',rgb=image,intrinsics=[220,220,120,90])
    return dict(camera=camera,observation=str(path))


class Backend:
    def __init__(self, root):
        self.root = root
        self.image = np.random.default_rng(12).integers(0,256,(180,240,3),dtype=np.uint8)
        self.change_binding = False
        self.aperture = .4
        self.move = Mock(return_value=dict(status='needs_image_review',motion_commanded=True))

    def binding(self, cameras):
        return dict(arm='new-arm',profile_sha256='changed' if self.change_binding else 'local-hardware')

    def runtime(self):
        return dict(state=dict(gripper_ratio=self.aperture),supports_rotations=True)

    def pose(self, state):
        return dict(position_m=state['ee_xyz_m'],rotation=np.eye(3).tolist())

    def capture(self, output):
        return dict(frames=[observation(output/'local-camera',self.image)],
                    snapshot=dict(url='fresh-image'))


@pytest.fixture
def registered(tmp_path):
    backend = Backend(tmp_path)
    frames = [observation(tmp_path/'success/local-camera',backend.image)]
    views = tmp_path/'success/report.json'
    capture = dict(frames=frames,snapshot=dict(source=str(views)))
    views.write_text(json.dumps(capture))
    after = dict(arm='new-arm',gripper_ratio=.4,ee_xyz_m=[.5,.6,.7],q_rad=[0]*5)
    moved = dict(kind='move_path_and_capture',status='needs_image_review',motion_commanded=True,
        motion_phase='empty_free',before=dict(after,ee_xyz_m=[.4,.3,.2]),after=after,
        stages=dict(capture=dict(report=capture)))
    receipt = tmp_path/'success.json'; receipt.write_text(json.dumps(moved))
    review = dict(kind='success',payload_state='empty',views=str(views),note='Actual successful empty-hand arrival')
    args = dict(hub_root=tmp_path,arm='new-arm',receipt=receipt,review=review,
        target='The fixture centre',camera_patches={'local-camera':BOXES},
        large_shift_fraction=.04,backend=backend)
    result = api.register_fixture_success(output=tmp_path/'reference',**args)
    return result,backend,args


def reach(tmp_path, registered, **options):
    reference,backend,_ = registered
    return api.reach_cached_fixture(hub_root=tmp_path,arm='new-arm',target='The fixture centre',
        reference=reference['receipt'],output=tmp_path/'attempt',duration_s=3.,backend=backend,**options)


@pytest.mark.parametrize('shift', [0,2,5])
def test_small_motion_uses_one_dispatch_and_no_reconstruction(tmp_path,registered,shift):
    ref,backend,_ = registered
    backend.image = np.roll(backend.image,shift,axis=1)
    fallback = Mock()
    result = reach(tmp_path,registered,mode='execute',fallback=fallback)
    assert result['route']=='reuse' and result['motion_commanded']
    assert backend.move.call_count == 1
    fallback.assert_not_called()
    request = backend.move.call_args.kwargs
    assert request['waypoint_targets'] == [[.4,.3,.2],[.5,.6,.7]]
    assert len(request['tool_rotations']) == 2
    assert 'waypoint_deltas' not in request
    assert request['execute'] is True
    assert not any('q_rad' in str(v) for v in request.values())
    assert result['snapshot']['url']=='fresh-image'


@pytest.mark.parametrize('change',['large','overhead','hardware','opening','payload','occluded'])
def test_changed_scene_routes_to_fresh_measurement_without_cached_motion(tmp_path,registered,change):
    _,backend,_ = registered
    if change=='large': backend.image = np.roll(backend.image,20,axis=1)
    if change=='overhead':
        old = backend.image.copy(); backend.image[21:63,132:192] = 0
        backend.image[21:63,152:212] = old[21:63,132:192]
    if change=='hardware': backend.change_binding=True
    if change=='opening': backend.aperture=.9
    if change=='occluded': backend.image[:]=0
    fallback = Mock(return_value=dict(status='planned',motion_commanded=False))
    result = reach(tmp_path,registered,fallback=fallback,payload_state='held' if change=='payload' else 'empty')
    assert result['route']=='remeasure'
    assert result['status']=='planned'
    backend.move.assert_not_called()
    assert fallback.call_count==1
    assert fallback.call_args.args[0]['reasons']


def test_observe_only_uses_capture_and_matching(tmp_path,registered):
    result = reach(tmp_path,registered,mode='observe')
    assert result['status']=='reference_reusable' and not result['motion_commanded']
    registered[1].move.assert_not_called()


@pytest.mark.parametrize('failure',['contact','unknown','exception'])
def test_no_fallback_or_retry_after_dispatch(tmp_path,registered,failure):
    _,backend,_ = registered
    fallback=Mock()
    if failure=='exception': backend.move.side_effect=TimeoutError('lost reply')
    else: backend.move.return_value=dict(status='contact' if failure=='contact' else 'motion_outcome_unknown',motion_commanded=True)
    result=reach(tmp_path,registered,mode='execute',fallback=fallback)
    assert backend.move.call_count==1
    fallback.assert_not_called()
    assert result.get('motion_outcome_unknown',False) == (failure!='contact')


@pytest.mark.parametrize('bad',['plan','contact','unknown','wrong-image','payload','no-review'])
def test_plans_and_unverified_outcomes_never_become_successes(tmp_path,registered,bad):
    _,_,args = registered
    args = dict(args,review=dict(args['review']))
    data = json.loads(args['receipt'].read_text())
    if bad=='plan': data['motion_commanded']=False
    if bad=='contact': data['status']='contact'
    if bad=='unknown': data['motion_outcome_unknown']=True
    if bad=='wrong-image': args['review']['views']='different-capture.json'
    if bad=='payload': args['review']['payload_state']='held'
    if bad=='no-review': args['review']['kind']='hypothesis'
    args['receipt'].write_text(json.dumps(data))
    with pytest.raises(ValueError): api.register_fixture_success(output=tmp_path/'bad',**args)


def test_binding_and_reference_images_survive_original_capture_removal(tmp_path,registered):
    import shutil
    ref,backend,_ = registered
    shutil.rmtree(tmp_path/'success')
    result=reach(tmp_path,registered,mode='observe')
    assert result['route']=='reuse'
    assert (Path(ref['receipt']).parent/ref['cameras']['local-camera']['observation']/'frame.npz').exists()


def test_constant_image_is_not_perfect_evidence(tmp_path):
    image=np.full((180,240,3),127,np.uint8)
    observation(tmp_path/'a',image); observation(tmp_path/'b',image)
    report=compare_fixture_observations(tmp_path/'a',tmp_path/'b',BOXES,large_shift_fraction=.04)
    assert report['route']=='remeasure'


def test_successful_path_keeps_cartesian_knots_without_executing_old_joints():
    backend=Mock()
    backend.pose.side_effect=lambda state:dict(position_m=state['q_rad'][:3],rotation=np.eye(3).tolist())
    moved=dict(before={'q_rad':[1,2,3,0,0]},after={'q_rad':[7,8,9,0,0]},
        stages=dict(motion=dict(result=dict(plan=dict(stages=[
            {'q':[4,5,6,0,0]},{'q':[7.1,8.1,9.1,0,0]}])))))
    route=api._successful_route(moved,backend)
    assert [p['position_m'] for p in route]==[[1,2,3],[4,5,6],[7,8,9]]
    assert 'not measured' in route[1]['provenance']
    assert all('q_rad' not in pose for pose in route)


def test_auto_fallback_discards_old_capture_and_saved_model(monkeypatch,tmp_path):
    root=Path(__file__).resolve().parents[3]
    sys.path.insert(0,str(root/'experiments/cap_rotation'))
    import fixture_entry
    def cached(**options):
        return options['fallback'](dict(output=tmp_path/'refreshed',mode='plan'))
    monkeypatch.setattr(api,'reach_cached_fixture',cached)
    original=fixture_entry.fixture_entry
    fresh=Mock(return_value={'status':'planned'})
    monkeypatch.setattr(fixture_entry,'fixture_entry',fresh)
    original(hub_root=tmp_path,arm='new',target='centre',output=tmp_path/'out',reference='ref.json',
        model='stale-model.json',reconstruction_options={'capture':'stale-pictures','target':'fixture'},
        offset_m=.03,duration_s=2.)
    kwargs=fresh.call_args.kwargs
    assert 'model' not in kwargs
    assert 'capture' not in kwargs['reconstruction_options']
