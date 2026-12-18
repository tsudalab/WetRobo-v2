"""Offline tilted-frame local response checks; no robot imported or accessed."""
import numpy as np
from empirical_motion import fit_image_jacobian
from probe_image_goal import solve_image_delta


def test_independent_displacement_and_true_vertical():
    response=np.array([[600.,-150.,-120.],[-20.,-700.,-80.]])
    probes=np.array([[.06,0,0],[0,.05,0],[0,0,.07],[-.03,.02,.04]])
    fitted=fit_image_jacobian(probes,probes@response.T)
    independent=np.array([.015,-.012,.012])
    image_delta=response@independent
    solved=solve_image_delta(fitted['jacobian_px_per_m'],image_delta,
                             [0,1,1],0.)
    np.testing.assert_allclose(solved,independent,atol=1e-12)
    assert fitted['motion_rank']==3
    assert fitted['registered'] is False
def test_composed_move_uses_proposal_and_returns_actual_capture(tmp_path):
    from probe_image_goal import reviewed_image_move
    calls=[]
    def propose(**kw):
        calls.append(('proposal',kw))
        return dict(current_state={'arm':'measured-arm'},delta_m=[.03,-.02,.02],motion_commanded=False)
    def move(**kw):
        calls.append(('move',kw))
        return dict(status='needs_image_review',snapshot={'url':'actual.png'},motion_commanded=True)
    result=reviewed_image_move(output=tmp_path/'attempt',camera='current-camera',
        duration_s=6,scene_review='reviewed supported push',execute=True,
        hub_root='hub',reviewed_anchors='observations.json',image_delta=[20,30],
        proposal_api=propose,move_api=move)
    assert [c[0] for c in calls]==['proposal','move']
    assert calls[1][1]['waypoint_deltas']==[[.03,-.02,.02]]
    assert calls[1][1]['arm']=='measured-arm'
    assert calls[1][1]['preserve_rotation'] is True
    assert result['snapshot']['url']=='actual.png'
    assert result['stages']['proposal']['motion_commanded'] is False
