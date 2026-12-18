"""Native straight-path verdicts and minimum distances remain unchanged."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
import sys
import numpy as np
import pytest
from test_fast_roll import roll, GoalArm
from test_angle_target_legacy import world

def load(label):
    spec=importlib.util.spec_from_file_location(label,Path(__file__).parent/label/'hub/clearance.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module

@pytest.mark.parametrize('margin',[.001,.02,.2])
def test_original_path_and_nearest_pair(world,monkeypatch,margin):
    old,new=load('baseline'),load('proposed')
    rng=np.random.default_rng(4)
    model=rng.normal(size=(70,3))*.03
    cloud=rng.normal(size=(1000,3))*.4
    monkeypatch.setitem(sys.modules,'hub.tool_roll',roll)
    sys.modules['hub'].lessons=SimpleNamespace(record=lambda *a,**k:None)
    source=dict(points=cloud,evidence_frame=world['frame'],evidence_transform=np.eye(4))
    for m in (old,new):
        monkeypatch.setattr(m,'link6_pose',lambda a:(np.eye(3),np.array([0.,0.,.5])))
        monkeypatch.setattr(m,'tool_model',lambda a:model)
        monkeypatch.setattr(m,'obstacles',lambda *a,**k:source)
    arm=GoalArm()
    first=old.check_path(arm,[[.1,0,.5],[.2,.1,.4]],margin_m=margin)
    second=new.check_path(arm,[[.1,0,.5],[.2,.1,.4]],margin_m=margin)
    assert first['ok']==second['ok']
    assert first['segments']==second['segments']
