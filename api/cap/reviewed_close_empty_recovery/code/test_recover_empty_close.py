"""Offline recovery tests: no automatic grasp or replay after a failed action."""
from types import SimpleNamespace
import pytest
import recover_empty_close as recovery
from cap_loop import save
from test_cap_loop import FakeBackend, actual


def setup(tmp_path, monkeypatch):
    b=FakeBackend();b.gap=.0014
    state=b.state;b.state=lambda:dict(state(),axis=[.1,0,-.995])
    b.arm=SimpleNamespace(profile={'gripper':{'empty_closed_ratio':.0014},
        'tool':{'jaw_point_link6_m':[0,0,.121]}},down_axis=lambda:[0,0,-1])
    b._lease=lambda:None;b.config={'empty_hover_deviation_deg':5}
    monkeypatch.setattr(recovery.HubBackend,'from_config',lambda config:b)
    config=tmp_path/'config.json';save(config,{})
    return b,config,tmp_path/'run'


def test_recovery_requires_empty_and_never_closes_again(tmp_path,monkeypatch):
    b,c,p=setup(tmp_path,monkeypatch)
    d=recovery.recover(c,p);review=tmp_path/'review.json';save(review,actual({'evidence':d['evidence']}))
    r=recovery.recover(c,p,.015,review)
    assert r['status']=='needs_grasp_review' and b.calls==['release','lower']
    assert b.pos==[0,0,-.015]
    with pytest.raises(ValueError):recovery.recover(c,p,.015,review)
    assert b.calls==['release','lower']


def test_recovery_rejects_payload_and_native_failure_is_latched(tmp_path,monkeypatch):
    b,c,p=setup(tmp_path,monkeypatch);b.gap=.6
    with pytest.raises(ValueError):recovery.recover(c,p)
    b.gap=.0014;p=tmp_path/'empty'
    d=recovery.recover(c,p);review=tmp_path/'review.json';save(review,actual({'evidence':d['evidence']}))
    b.fail='lower';r=recovery.recover(c,p,.015,review)
    assert r['status']=='fault' and b.calls==['release','lower','hold']
    with pytest.raises(ValueError):recovery.recover(c,p,.015,review)
