"""Check measured-plane translation in tilted robot frames without hardware."""
import numpy as np
import pytest
from scipy.spatial.transform import Rotation
from table_approach import vertical_distance, motion_status, table_waypoint_deltas


def test_plane_translation_is_frame_independent():
    rotation = Rotation.from_rotvec([.4,.8,-.2])
    shift = np.array([3.,-1.,2.])
    normal, up = rotation.apply([[0,0,1],[0,0,1]])
    plane = rotation.apply([2,3,4])+shift
    jaw = rotation.apply([2.2,3.1,4.3])+shift
    current, distance = vertical_distance(normal, plane, jaw, up, .06)
    assert current == pytest.approx(.3)
    assert distance == pytest.approx(-.24)


def test_payload_loss_is_not_reported_as_successful_approach():
    assert motion_status({'motion_commanded': True, 'attachment_guard':
        {'fault': 'aperture changed'}}) == 'attachment_uncertain'
    assert motion_status({'motion_commanded': True, 'error': 'interrupted'}) == 'motion_interrupted'
    assert motion_status({'motion_commanded': True}) == 'needs_image_review'


def test_route_keeps_transit_height_before_descent():
    up=np.array([0.,1.,1.])/np.sqrt(2)
    lateral=np.array([.2,.1,-.1])
    route=table_waypoint_deltas(lateral,-.15,up)
    assert np.asarray(route[0])@up == pytest.approx(0.)
    np.testing.assert_allclose(np.asarray(route[1])-route[0],-.15*up)
    assert len(table_waypoint_deltas(np.zeros(3),-.15,up))==1
