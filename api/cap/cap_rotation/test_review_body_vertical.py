"""Robot-free direction/face reconstruction checks, 2026-10-24."""
import numpy as np
from review_body_vertical import direction_from_planes, face_from_directions
from review_body_vertical import attachment_angles


def test_two_camera_direction_planes_and_face():
    up=np.array([0.,1.,1.]);up/=np.linalg.norm(up)
    longitudinal=np.array([1.,0.,0.])
    width=np.cross(up,longitudinal)
    # Back-projected image lines from two distinct camera origins.
    origins=[np.array([.1,.3,.8]),np.array([-.2,.8,.4])]
    axes=[]
    for direction in (longitudinal,width):
        planes=[np.cross(-origin,direction-origin) for origin in origins]
        planes=[normal/np.linalg.norm(normal) for normal in planes]
        actual,_=direction_from_planes(planes,up)
        assert abs(actual@direction)>1-1e-12
        axes.append(actual)
    face=face_from_directions(*axes,up)
    np.testing.assert_allclose(face['normal_robot_hypothesis'],up,atol=1e-12)
    assert abs(face['direction_angle_deg']-90)<1e-10


def test_signed_lines_do_not_change_face_plane():
    a=np.array([1.,0.,0.]);b=np.array([0.,1.,1.]);b/=np.linalg.norm(b)
    up=np.array([0.,0.,1.])
    first=face_from_directions(a,b,up)
    second=face_from_directions(-a,b,up)
    np.testing.assert_allclose(first['normal_robot_hypothesis'],second['normal_robot_hypothesis'])
    assert abs(first['face_tilt_from_horizontal_deg']-45)<1e-10


def test_level_closing_rigid_face_geometry_distinguishes_regrasp():
    compatible=attachment_angles([1,0,0],[0,0,1],[0,0,1])
    incompatible=attachment_angles([1,0,0],[1,0,0],[0,0,1])
    assert compatible['minimum_face_tilt_with_horizontal_closing_deg']==0
    assert incompatible['minimum_face_tilt_with_horizontal_closing_deg']==90
    assert incompatible['measured_model_closing_tilt_deg']==0
