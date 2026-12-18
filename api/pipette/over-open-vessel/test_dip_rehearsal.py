"""Offline tests for the reviewed tray rehearsal. No arm connection."""
import numpy as np
import pytest
import dip_rehearsal as tr


def test_lead_review_keeps_image_bow_separate_from_travel(tmp_path,monkeypatch):
    for key,z in [('before',.2),('raised',.208)]:
        folder=tmp_path/key
        folder.mkdir()
        tr.dump(folder/'feedback.json',dict(after=dict(jaw=[0,0,z]),external_Nm=[z]))
    tr.dump(folder/'pose.json',dict(tip=[0,200,0]))
    monkeypatch.setattr(tr.cap.tb,'camera',lambda *args:None)
    monkeypatch.setattr(tr.cap.tb,'ray',lambda cam,uv:(np.zeros(3),np.array([*uv,1.])))
    report=tr.lead_review(tmp_path,baseline='before',raised='raised',camera='fixed',
                          end_uv=[1,2],cap_uv=[4,6],cap_height_mm=100,
                          trace=[[0,0],[3,4],[6,0]])
    assert report['remaining_horizontal_cm']==pytest.approx(50)
    assert report['jaw_rise_mm']==pytest.approx(8)
    assert report['external_change_Nm']==pytest.approx([.008])
    assert report['visible_segment']==dict(chord_px=6,excess_px=4,bow_px=4)


def test_immersed_end_and_straight_exit():
    cfg=dict(mouth_mm=[100,200,160],mouth_axis=[0,.05,1],end_mm=[0,0,-35],
             tip_length_mm=115,carry_az=30,pitch=0,surface_mm=82,immersion_mm=3,hover_mm=24)
    p=tr.endpoints(cfg)
    for k,(jaw,axis,line) in p.items():
        m=tr.observed_end(dict(jaw=jaw,axis=axis,closing=line),cfg)
        np.testing.assert_allclose(m['lateral_mm'],0,atol=1e-8)
        if k=='inside':
            assert m['below_surface_mm']==pytest.approx(3)
        else:
            assert m['above_rim_mm']==pytest.approx(24)
    np.testing.assert_allclose(p['hover'],p['exit'])


def test_hook_travel_uses_vertical_even_with_tilted_grip():
    p=tr.stand_poses(dict(grip_az=20,grip_pitch=-15,grip_mm=[300,100,200],
                          end_mm=[0,0,-50],lift_mm=30,back_mm=80))
    assert p['lifted'][0][2]-p['around'][0][2]==pytest.approx(.03)
    assert p['pulled'][0][2]==p['lifted'][0][2]
    assert np.linalg.norm(p['pulled'][0]-p['lifted'][0])==pytest.approx(.08)


def test_resume_separates_missing_picture_from_missing_move(tmp_path):
    for i in [0,1]:
        name=f'move{i}'
        d=tmp_path/name
        d.mkdir()
        tr.dump(d/'request.json',dict(request=dict(id=name,phase=2),start=i*12))
        tr.dump(d/'result.json',{})
    tr.dump(tmp_path/'move0.json',dict(seconds=4))
    state=tr.progress(tmp_path)
    assert state['last']['motion_receipt'] and state['last']['seconds'] is None
    assert state['phases'][2]['command_s']==4
    assert state['phases'][2]['elapsed_s']==12


def test_side_reference():
    assert tr.side_reading([22,63],[20,100],[20,50],75)==pytest.approx(55.5)


def test_stand_review_separates_gripping_from_raising(tmp_path,monkeypatch):
    tracks={k:['side',[[3,4]],[0,0,10,10]] for k in ('footTop','footBase')}
    cfg=dict(stand_tracks=tracks)

    def pair(dest,label,points,crop):
        # One pixel of stand displacement on grip. On lift, two more
        # pixels of camera motion affect both the stand and its support.
        dy={'take':(1,0),'lift':(4,2),'carry':(3,1),'release':(3,2)}[dest.parent.name]
        return dict(start=points,end=[[3,4+dy[label=='footBase']]],change_deg=0.)

    monkeypatch.setattr(tr.cap.tb.st,'body_pair',pair)
    for name,phase,action,width,load in [('stand_view','preflight','look',50,0),
                                        ('take','lead','aperture',30,.1),
                                        ('lift','lead','waypoint',30,.2),
                                        ('carry','lead','waypoint',30,.2),
                                        ('release','return','aperture',45,.05)]:
        dest=tmp_path/name
        dest.mkdir()
        (dest/'side0.png').touch()
        opts=dict(phase=phase,action=action,width_mm=width,loaded=action=='waypoint')
        tr.dump(dest/'request.json',dict(request=opts,before=dict(width_mm=50)))
        feedback=dict(load=[load],external_Nm=[load],after=dict(jaw=[0,0,load]))
        tr.dump(dest/'feedback.json',feedback)
        report=tr.stand_review(tmp_path,dest,cfg,feedback)
        if name in ('lift','carry','release'):
            assert report['lift_reference']=='lift'
            assert report['since_lift_px']['footTop'][0,1]==(-1 if name=='release' else 0)
        if name in ('lift','release'):
            assert report['grip_reference']=='take'
            foot=report['support_motion']['footTop']
            assert foot['drift_relative_to_footBase_px'][0,1]==(1 if name=='lift' else 0)
            assert report['external_change_Nm']==pytest.approx([load-.1])
            assert report['since_grip_px']['footBase'][0,1]==2


def test_first_live_review_once_without_motion(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import cv2

    setup=tmp_path/'setup.json'
    tr.dump(setup,dict(holder='carrier',cams=['wrist','side']))
    arm=SimpleNamespace(torque=lambda: [])
    hand=SimpleNamespace(arm=arm,pose=lambda: dict(jaw=[0,0,0]),robot=lambda p:p)
    monkeypatch.setattr(tr,'Arm',lambda name:arm)
    monkeypatch.setattr(tr.bench,'Hand',lambda a:hand)
    monkeypatch.setattr(tr,'grasp_target',lambda a,p:{})
    calls=[]

    def capture(a,dest,cams,n):
        calls.append(cams)
        for cam in cams:
            cv2.imwrite(str(dest/(cam+'0.png')),np.zeros((12,20,3),np.uint8))

    def eof():
        raise EOFError

    monkeypatch.setattr(tr,'at',capture)
    monkeypatch.setattr('builtins.input',eof)
    args=['dip_rehearsal.py',str(tmp_path),str(setup)]
    monkeypatch.setattr(tr.sys,'argv',args)
    tr.main()
    assert not calls
    args.append('--execute')
    tr.main()
    receipt=tr.read(tmp_path/'stand_view.json')
    assert receipt['request']['action']=='look'
    sheet,wrist,side=receipt['result']['pictures']
    assert cv2.imread(sheet).shape[:2]==(12,40)
    assert wrist.endswith('wrist0.png') and side.endswith('side0.png')
    tr.main()
    assert calls==[['wrist','side']]
    assert tr.progress(tmp_path)['last']['id']=='stand_view'
