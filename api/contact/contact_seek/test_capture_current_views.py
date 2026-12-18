"""No-arm checks for native descent-result preservation during camera capture."""
import sys
import types
import run as api


def test_delegates_runtime_camera_set_without_rewriting_contact(tmp_path,monkeypatch):
    calls=[]
    def capture(**kw):
        calls.append(kw)
        return {'snapshot':{'url':'current-image'},'after':{'gripper_ratio':.4}}
    monkeypatch.setitem(sys.modules,'hub.multiview',types.SimpleNamespace(snapshot_all=capture))
    result={'operation':{'status':'load_event_unclassified','table_contact_confirmed':False}}
    api.capture_current_views(result,arm='other-arm',output=tmp_path,cameras=['one','two'])
    assert calls==[{'arm':'other-arm','cameras':['one','two'],'output':tmp_path/'views'}]
    assert result['operation']['table_contact_confirmed'] is False
    assert result['multiview']['snapshot']['url']=='current-image'


def test_failed_capture_retains_partial_motion_without_retry(tmp_path,monkeypatch):
    calls=[]
    def capture(**kw):
        calls.append(kw)
        raise RuntimeError('camera offline')
    monkeypatch.setitem(sys.modules,'hub.multiview',types.SimpleNamespace(snapshot_all=capture))
    result={'operation':{'status':'load_event_unclassified'},'after':{'q_rad':[.1]*6}}
    api.capture_current_views(result,arm='a',output=tmp_path,cameras=['head'])
    assert len(calls)==1 and result['after']['q_rad']==[.1]*6
    assert result['multiview_error']=='RuntimeError: camera offline'
    assert result['operation']['status']=='load_event_unclassified'


def test_default_does_not_add_capture(tmp_path):
    result={'operation':{'status':'contact_not_detected'}}
    api.capture_current_views(result,arm='a',output=tmp_path,cameras=None)
    assert list(result)==['operation']
