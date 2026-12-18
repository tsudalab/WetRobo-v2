"""Combined API orchestration: real review binding and failure retention."""
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import pytest
import reviewed_trial as trial

if os.environ.get('WETROBO_HUB_ROOT'):sys.path.insert(0,os.environ['WETROBO_HUB_ROOT'])
views_module=pytest.importorskip('hub.multiview')


@pytest.fixture
def setup(tmp_path,monkeypatch):
    config=dict(hub_root=os.environ.get('WETROBO_HUB_ROOT','.'),arm='test-arm',
                camera='test-camera',cameras=['a','b','c'],duration_s=5)
    calls=[]
    def snapshot(**kw):
        return dict(frames=[{'camera':c} for c in config['cameras']],
                    snapshot={'source':str(kw['output']/'report.json'),'url':'test-image'})
    def reviewer(views,output):
        return dict(observation=views['snapshot']['source'],cameras=config['cameras'],
                    empty_gripper=True,free_rotation_region=True,reviewer='test',notes='reviewed fixture')
    def execute(command,**kw):
        calls.append(command)
        out=Path(command[command.index('--output')+1]);out.mkdir()
        (out/'report.json').write_text(json.dumps(dict(result=dict(reached=True,achieved_angle_deg=29.9,
            remaining_angle_deg=.1),views=dict(snapshot={'url':'final-image'}))))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(views_module,'snapshot_all',snapshot)
    monkeypatch.setattr(trial.subprocess,'run',execute)
    return config,calls,reviewer,tmp_path/'trial'


def test_one_call_binds_capture_and_returns_all_stages(setup):
    config,calls,reviewer,out=setup
    report=trial.run_trial(config,30,out,reviewer)
    assert report['status']=='reached' and report['achieved_angle_deg']==29.9
    assert len(calls)==1 and [s['stage'] for s in report['stages']]==['capture','image_review','rotation']
    assert calls[0][calls[0].index('--reviewed-views')+1]==str(out/'before/report.json')
    assert report['snapshot']['url']=='final-image'


def test_unbound_review_never_dispatches(setup):
    config,calls,reviewer,out=setup
    report=trial.run_trial(config,30,out,lambda views,output:{**reviewer(views,output),'observation':'wrong-image'})
    assert report['status']=='failed' and not calls


def test_completed_run_is_not_dispatched_twice(setup):
    config,calls,reviewer,out=setup
    trial.run_trial(config,30,out,reviewer)
    with pytest.raises(FileExistsError):trial.run_trial(config,30,out,reviewer)
    assert len(calls)==1
