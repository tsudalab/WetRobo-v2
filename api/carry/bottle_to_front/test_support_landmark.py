"""Reject unreliable support evidence without any robot access, 2026-10-22."""
from copy import deepcopy
import pytest
from support_landmark import verify_landmark_support


def evidence():
    point = dict(kind='reviewed_multiview_point_hypothesis', usable_candidate=True,
        point_robot_m=[.2,.1,.5], ray_distance_m=[.003,.003],
        views=[{'frame_s':99.}, {'frame_s':99.}])
    review = dict.fromkeys(('same_landmark','baseline_visually_supported','current_base_contact_visible',
        'no_other_support','upright_height_comparable'),True)
    return point,deepcopy(point),review


def test_tilted_runtime_vertical_and_recorded_delta():
    base,now,review=evidence()
    now['point_robot_m']=[.3,.103,.496]
    assert verify_landmark_support(base,now,review,[0,1,1],100)['height_delta_m']==pytest.approx(-.001/2**.5)


@pytest.mark.parametrize('bad', ['height','stale','future','inconsistent','missing_contact','one_view','nan','residual','vertical'])
def test_rejects_unproven_support(bad):
    base,now,review=evidence();vertical=[0,1,1]
    if bad=='height':now['point_robot_m'][2]+=.02
    if bad=='stale':now['views'][0]['frame_s']=-21
    if bad=='future':now['views'][0]['frame_s']=101
    if bad=='inconsistent':now['usable_candidate']=False
    if bad=='missing_contact':review['current_base_contact_visible']=False
    if bad=='one_view':now['views']=now['views'][:1]
    if bad=='nan':now['point_robot_m'][0]=float('nan')
    if bad=='residual':now['ray_distance_m'][0]=.01
    if bad=='vertical':vertical=[0,0,0]
    with pytest.raises(ValueError):verify_landmark_support(base,now,review,vertical,100)
