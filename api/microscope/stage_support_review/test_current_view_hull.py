"""Robot-free checks for finite current-view hull geometry."""
import numpy as np
import pytest
from current_view_hull import bounded_intersection, support_footprint, propose_centering


def test_bounds_preserve_known_box():
    spaces = np.vstack([np.c_[np.eye(3), -np.array([2., 3., 4.])],
                        np.c_[-np.eye(3), np.array([1., 1., 1.])]])
    vertices = bounded_intersection(spaces)
    np.testing.assert_allclose(vertices.min(axis=0), [1, 1, 1], atol=1e-10)
    np.testing.assert_allclose(vertices.max(axis=0), [2, 3, 4], atol=1e-10)


@pytest.mark.parametrize('spaces', [[[1, 0, 0, -1]],
    [[1, 0, 0, 0], [-1, 0, 0, 1]]])
def test_unbounded_or_inconsistent_cones_rejected(spaces):
    with pytest.raises(ValueError, match='finite common volume'):
        bounded_intersection(spaces)


@pytest.mark.parametrize('tilted', [False, True])
def test_current_footprint_measures_overhang_in_runtime_frame(tilted):
    from scipy.spatial.transform import Rotation
    rotation = Rotation.from_rotvec([.2, -.4, .3]).as_matrix() if tilted else np.eye(3)
    vertices = np.array([[.2, .2, .3], [.8, .2, .3], [1.1, .8, .3], [.2, .8, .5]])
    surface = np.array([[0., 0., 0.], [1., 0., 0.], [1., 1., 0.], [0., 1., 0.]])
    shift = np.array([.7, -.1, .8])
    up = rotation@np.array([0., 0., 1.])
    result = support_footprint(vertices@rotation.T+shift, surface@rotation.T+shift, up)
    assert result['minimum_whole_volume_margin_m'] == pytest.approx(-.1)
    assert result['plane_gap_interval_m'] == pytest.approx([.3, .5])
    np.testing.assert_allclose((np.asarray(result['footprint_robot_m'])-shift)@up, 0., atol=1e-12)
    assert not result['release_authorized']


def test_inconsistent_support_height_is_not_flattened():
    with pytest.raises(ValueError, match='one horizontal plane'):
        support_footprint(np.ones((4, 3)), [[0, 0, 0], [1, 0, .02], [0, 1, 0]], [0, 0, 1])


@pytest.mark.parametrize('tilted', [False, True])
def test_centering_uses_all_supports_in_runtime_frame(tilted):
    from scipy.spatial.transform import Rotation
    rotation = Rotation.from_rotvec([.4, -.2, .7]).as_matrix() if tilted else np.eye(3)
    vertices = np.array([[-.03, .02, .1], [.03, .02, .1], [.03, .08, .1], [-.03, .08, .2]])
    surface = np.array([[0., 0., 0.], [.2, 0., 0.], [.2, .2, 0.], [0., .2, 0.]])
    alternatives = [surface@rotation.T, (surface+[.01, 0, .02])@rotation.T]
    result = propose_centering(vertices@rotation.T, alternatives, rotation@[0., 0., 1.])
    np.testing.assert_allclose(result['delta_m'], rotation@[.045, 0, 0], atol=1e-8)
    assert result['status'] == 'needs_motion_review'
    assert min(result['after_minimum_margins_m']) >= .005-1e-8
    assert not result['motion_commanded'] and not result['release_authorized']
    result = propose_centering(vertices@rotation.T, alternatives, rotation@[0., 0., 1.],
                               max_translation_m=.02)
    assert result['status'] == 'translation_limit_exceeded'


def test_centering_refuses_object_too_large_for_support():
    vertices = [[0, 0, .1], [.3, 0, .1], [.3, .3, .1], [0, .3, .2]]
    surface = [[0, 0, 0], [.2, 0, 0], [.2, .2, 0], [0, .2, 0]]
    result = propose_centering(vertices, [surface], [0, 0, 1])
    assert result['status'] == 'centering_infeasible'
    assert 'delta_m' not in result
