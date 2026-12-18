"""Verify durable home motion outcomes without robot hardware."""
import json
import sys
from types import ModuleType, SimpleNamespace
import pytest
from reviewed_home import run


@pytest.mark.parametrize('failure', [False, True])
def test_capture_retains_motion_outcome(monkeypatch, tmp_path, failure):
    calls = []
    class Arm:
        def __init__(self, name): self.name = name
        def state(self): return {'arm': self.name}
        def go_home(self):
            calls.append('home')
            if failure: raise RuntimeError('native interruption')
            return {'measured': True}
        def hold(self): calls.append('hold')
    hub = ModuleType('hub')
    hub.identity = SimpleNamespace(load_token=lambda name: 'test')
    hub.leases = SimpleNamespace(renew=lambda *a: calls.append('renew'))
    monkeypatch.setitem(sys.modules, 'hub', hub)
    monkeypatch.setitem(sys.modules, 'hub.motion', SimpleNamespace(Arm=Arm))
    def capture(**kwargs):
        calls.append('capture')
        return {'stationary': True}
    monkeypatch.setitem(sys.modules, 'capture_views', SimpleNamespace(capture_views=capture))
    result = run(hub_root=tmp_path, arm='test', output=tmp_path/'run',
                 review='empty route reviewed', execute=True)
    assert calls == ['renew','home','hold','capture']
    assert result['motion_commanded'] is True
    assert result['status'] == ('motion_error' if failure else 'needs_image_review')
    assert json.loads((tmp_path/'run/report.json').read_text()) == result
