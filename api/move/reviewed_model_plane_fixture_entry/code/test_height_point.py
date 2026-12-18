"""Check delegated height hypotheses without a camera or arm."""
from types import SimpleNamespace
import pytest
from measure_scene import project_height_point


def test_projection_retains_measured_plane_and_calls_native_intersection():
    calls = []
    plane = {'normal': [0., 0., 1.], 'offset_m': -.5}
    def ray(frame, elevated, u, v):
        calls.append((frame, elevated, u, v))
        return [.1, .2, .53]
    result = project_height_point(SimpleNamespace(ray_to_plane=ray), 'frame', plane, 23, 45, .03)
    assert calls == [('frame', {'normal': [0., 0., 1.], 'offset_m': -.53}, 23., 45.)]
    assert plane['offset_m'] == -.5
    assert result['method'] == 'ray_plane_height_hypothesis'
    assert result['height_hypothesis_m'] == .03
    assert result['point_m'] == [.1, .2, .53]


def test_absent_intersection_remains_missing():
    result = project_height_point(SimpleNamespace(ray_to_plane=lambda *args: None),
        'frame', {'normal': [0, 0, 1], 'offset_m': -.5}, 0, 0, .03)
    assert result['point_m'] is None


@pytest.mark.parametrize('plane,height', [(None, .03), ({'offset_m': 0}, float('nan'))])
def test_missing_plane_or_nonfinite_hypothesis_is_input_error(plane, height):
    with pytest.raises(ValueError):
        project_height_point(None, 'frame', plane, 0, 0, height)


@pytest.mark.parametrize('camera_height,expected_offset', [(1., .4), (1.2, .6)])
def test_model_plane_uses_current_transform_and_preserves_partial_authority(tmp_path, camera_height, expected_offset):
    import json
    import numpy as np
    from measure_scene import project_model_part_point
    completion = tmp_path/'completion.json'
    scene = tmp_path/'scene.json'
    completion.write_text(json.dumps(dict(parts=[dict(name='shelf', plane_height_m=.4)],
        capture='archived-capture', collision_ready=False, motion_ready=False)))
    scene.write_text(json.dumps(dict(basis_robot_to_level=np.eye(3).tolist(), level_shift=[0, 0, .2])))
    rotation = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])
    calls = []
    def transform(camera, points):
        assert camera == 'fresh-camera'
        return points@rotation.T + [0, 0, camera_height]
    def intersect(frame, plane, u, v):
        calls.append(plane)
        return [.1, -.4, 2.]
    result = project_model_part_point(SimpleNamespace(to_robot=transform, ray_to_plane=intersect),
        SimpleNamespace(camera='fresh-camera'),
        dict(completion=str(completion), scene_report=str(scene), part='shelf'), 10, 20)
    assert calls[0]['normal'] == pytest.approx([0., 1., 0.])
    assert calls[0]['offset_m'] == pytest.approx(expected_offset)
    assert result['point_m'] == [.1, -.4, 2.]
    assert result['model_plane']['motion_ready'] is False
    assert result['model_plane']['capture'] == 'archived-capture'


def test_model_plane_retains_native_calibration_refusal(tmp_path):
    import json
    from measure_scene import project_model_part_point
    completion, scene = tmp_path/'parts.json', tmp_path/'scene.json'
    completion.write_text(json.dumps(dict(parts=[dict(name='support', plane_height_m=.2)])))
    scene.write_text(json.dumps(dict(basis_robot_to_level=[[1,0,0],[0,1,0],[0,0,1]], level_shift=[0,0,0])))
    def refused(*args):
        raise RuntimeError('camera calibration withdrawn')
    with pytest.raises(RuntimeError, match='withdrawn'):
        project_model_part_point(SimpleNamespace(to_robot=refused), SimpleNamespace(camera='refused'),
            dict(completion=str(completion), scene_report=str(scene), part='support'), 10, 20)


def test_region_centre_uses_metric_midpoint_not_pixel_average(monkeypatch):
    import numpy as np
    import measure_scene as api
    frame = SimpleNamespace(fx=100., fy=100., cx=0., cy=0.)
    def project(vision, frame, specification, u, v):
        return dict(point_m=[u/100., v/100., 1+u/100.],
                    model_plane={'plane': {'normal': [-1,0,1]}})
    monkeypatch.setattr(api, 'project_model_part_point', project)
    result = api.project_model_region_centre(None, frame, {}, [[0,0],[100,0]])
    np.testing.assert_allclose(result['point_m'], [.5,0,1.5])
    assert result['pixel'][0] == pytest.approx(100/3)
    assert result['pixel'][0] != 50


@pytest.mark.parametrize('reverse', [False, True])
def test_polygon_centre_is_area_weighted_and_order_invariant(monkeypatch, reverse):
    import measure_scene as api
    frame = SimpleNamespace(fx=1., fy=1., cx=0., cy=0.)
    monkeypatch.setattr(api, 'project_model_part_point', lambda v,f,s,u,w:
        dict(point_m=[u,w,2.], model_plane={'plane': {'normal':[0,0,1]}}))
    polygon = [[0,0],[4,0],[4,1],[1,1],[1,4],[0,4]]
    result = api.project_model_region_centre(None, frame, {}, polygon[::-1] if reverse else polygon)
    assert result['point_m'] == pytest.approx([9.5/7,9.5/7,2])
