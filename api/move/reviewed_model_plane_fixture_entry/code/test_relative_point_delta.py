"""No-arm tests for observed reference-to-target displacement."""
import numpy as np
import pytest
from measure_scene import relative_point_delta


@pytest.mark.parametrize('translation', [[0, 0, 0], [2, -3, 4]])
def test_reference_mean_and_runtime_vertical_cancel_common_origin(translation):
    shift = np.array(translation)
    points = {'left': [1, 2, 3], 'right': [1, 4, 3], 'cap': [1.2, 3.1, 2.7]}
    report = dict(camera='current-camera', frame_s=123,
        selections={k: {'point_robot_m': (np.array(v)+shift).tolist()} for k, v in points.items()})
    result = relative_point_delta(report, target='cap', references=['left', 'right'],
                                  up=[0, 2, 0], target_offset_m=.05)
    np.testing.assert_allclose(result['delta_m'], [.2, .15, -.3])
    assert result['frame_s'] == 123


def test_missing_depth_is_not_replaced_with_model_point():
    with pytest.raises(KeyError):
        relative_point_delta({'selections': {'cap': {}, 'tip': {}}},
                             target='cap', references=['tip'], up=[0, 0, 1])


def test_intermediate_carry_scales_measured_displacement_and_vertical_offset():
    report=dict(camera='side',frame_s=100,selections={
        'cap':{'point_robot_m':[.1,.2,.3]},'stage':{'point_robot_m':[.5,.6,.7]}})
    result=relative_point_delta(report,target='stage',references=['cap'],
        up=[0,0,1],target_offset_m=.2,fraction=.25)
    np.testing.assert_allclose(result['full_delta_m'],[.4,.4,.6])
    np.testing.assert_allclose(result['delta_m'],[.1,.1,.15])
    assert result['fraction']==.25


def test_remote_table_height_preserves_horizontal_alignment_in_tilted_robot_frame():
    up = np.array([0., 1., 1.]) / np.sqrt(2.)
    jaw = np.array([.2, .4, .8])
    table = jaw + np.array([3., 2., -2.]) - .25 * up
    report = dict(camera='accepted-camera', frame_s=23, selections={
        'jaw': {'point_robot_m': jaw.tolist()},
        'table': {'point_robot_m': table.tolist()}})
    result = relative_point_delta(report, target='table', references=['jaw'],
        up=up, target_offset_m=.04, vertical_only=True)
    np.testing.assert_allclose(result['delta_m'], -.21 * up, atol=1e-12)
    assert result['vertical_only']
    assert np.linalg.norm(result['full_delta_m']) > 3
