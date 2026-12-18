"""Hardware-free exact-frame composition and failure-evidence tests."""
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import time
import numpy as np
import pytest
import capture_views as api


def setup(tmp_path, monkeypatch, *, mismatch=False, age=0., stationary=True, refused=False):
    calls = []
    spec = {'cameras': {name: {'point': [u/199., v/199.], 'review': 'Same reviewed landmark'}
                           for name,u,v in [('a',120,100), ('b',80,120 if mismatch else 100)]}}
    selections = tmp_path/'points.json'
    selections.write_text(json.dumps(spec))
    def frame(camera,rgb,depth,fx,fy,cx,cy,sx,sy,stamp):
        return SimpleNamespace(camera=camera,rgb=rgb,depth=depth,fx=fx,fy=fy,cx=cx,cy=cy,
                               unix_s=stamp,age_s=time.time()-stamp)
    def transform(camera,points):
        if refused:
            raise RuntimeError('Camera calibration refused')
        return points + np.array([-.2 if camera=='a' else .2, 0, 0])
    vision = SimpleNamespace(Frame=frame,to_robot=transform,
        point_at=lambda *a,**k: {'point_m':None},
        snapshot=lambda *a: pytest.fail('Unexpected second camera capture'))
    monkeypatch.setitem(sys.modules,'hub',SimpleNamespace(vision=vision))
    def capture(**args):
        calls.append(args)
        output=Path(args['output']);output.mkdir()
        rows=[]
        stamp=time.time()-age
        for name in ('a','b'):
            folder=output/name;folder.mkdir()
            np.savez(folder/'frame.npz',rgb=np.zeros((200,200,3),np.uint8),
                     depth=np.ones((2,2)),intrinsics=[100.,100.,100.,100.])
            (folder/'report.json').write_text(json.dumps(dict(camera=name,frame_s=stamp)))
            rows.append(dict(camera=name,frame_unix_s=stamp,observation=str(folder)))
        report=dict(stationary=stationary,frames=rows,
                    before=dict(gripper_ratio=.98),after=dict(gripper_ratio=.98),
                    snapshot=dict(url='http://example.test/current.png'))
        (output/'report.json').write_text(json.dumps(report))
        return report
    monkeypatch.setattr(api,'capture_views',capture)
    return dict(hub_root='/unused',output=tmp_path/'capture',selections=selections),calls


def test_capture_and_measure_exact_saved_frames_once(tmp_path,monkeypatch):
    args,calls=setup(tmp_path,monkeypatch)
    result=api.capture_and_triangulate(**args)
    assert len(calls)==1
    assert result['status']=='needs_image_review'
    measured=result['stages']['triangulation']['report']
    assert measured['frames_reused'] and measured['usable_candidate']
    assert np.allclose(measured['point_robot_m'],[0,0,1])
    assert measured['views'][0]['frame_s']==result['stages']['capture']['report']['frames'][0]['frame_unix_s']
    assert json.loads(Path(result['receipt']).read_text())==result
    assert not result['motion_commanded']


def test_bad_correspondence_is_not_success(tmp_path,monkeypatch):
    args,_=setup(tmp_path,monkeypatch,mismatch=True)
    result=api.capture_and_triangulate(**args)
    assert result['status']=='rejected'
    assert not result['stages']['triangulation']['report']['usable_candidate']


@pytest.mark.parametrize('options,stage',[
    ({'age':20},'triangulation'), ({'stationary':False},'capture'),
    ({'refused':True},'triangulation')])
def test_failure_preserves_captured_images(tmp_path,monkeypatch,options,stage):
    args,_=setup(tmp_path,monkeypatch,**options)
    result=api.capture_and_triangulate(**args)
    assert result['status']==stage+'_error'
    assert result['stages']['capture']['report']['snapshot']['url'].endswith('current.png')
    assert Path(result['receipt']).is_file()


def test_output_reuse_does_not_recapture(tmp_path,monkeypatch):
    args,calls=setup(tmp_path,monkeypatch)
    api.capture_and_triangulate(**args)
    with pytest.raises(FileExistsError):
        api.capture_and_triangulate(**args)
    assert len(calls)==1


def test_custom_measurement_output_and_threshold(tmp_path,monkeypatch):
    args,_=setup(tmp_path,monkeypatch)
    result=api.capture_and_triangulate(**args,measurement_output=tmp_path/'measured',
                                     ray_tolerance_m=.003,max_condition_number=500.)
    measured=result['stages']['triangulation']['report']
    assert (tmp_path/'measured/report.json').is_file()
    assert measured['ray_tolerance_m']==.003
    assert measured['max_condition_number']==500.


def test_exact_capture_loader_rejects_changed_metadata(tmp_path,monkeypatch):
    args,_=setup(tmp_path,monkeypatch)
    api.capture_views(hub_root=args['hub_root'],output=args['output'])
    path=args['output']/'a/report.json'
    data=json.loads(path.read_text());data['frame_s']-=1;path.write_text(json.dumps(data))
    measure=api._triangulator()
    with pytest.raises(ValueError,match='metadata mismatch'):
        measure(**{k:v for k,v in args.items() if k!='output'},output=tmp_path/'measurement',
                capture_report=args['output']/'report.json',max_frame_age_s=5.)


def test_mount_record_uses_selected_phase_without_recapture(tmp_path,monkeypatch):
    args,calls=setup(tmp_path,monkeypatch)
    stamp=time.time()
    record=dict(cameras={},before={'q_rad':[0.]},after={'q_rad':[.0038]},
                max_joint_change_rad=.0038)
    for camera in ('a','b'):
        path=tmp_path/f'{camera}.npz'
        np.savez(path,rgb_0=np.zeros((200,200,3),np.uint8),
                 rgb_1=np.full((200,200,3),37,np.uint8),
                 depth_0=np.zeros((2,2)),depth_1=np.ones((2,2)),
                 intrinsics=[100.,100.,100.,100.],depth_scale=[100.,100.],
                 frame_times=[stamp-10,stamp])
        record['cameras'][camera]={'data':str(path)}
    source=tmp_path/'mount.json';source.write_text(json.dumps(record))
    measured=api._triangulator()(**args,mount_record=source,mount_frame_index=1,
                                 max_frame_age_s=5.)
    assert not calls
    assert np.allclose(measured['point_robot_m'],[0,0,1])
    assert measured['frames_reused'] and not measured['motion_commanded']
    assert measured['mount_pose_evidence']['max_joint_change_rad']==.0038
    assert measured['mount_frame_index']==1
    from PIL import Image
    assert np.asarray(Image.open(args['output']/'a-raw.png'))[0,0,0]==37
    assert measured['views'][0]['frame_s']==stamp
