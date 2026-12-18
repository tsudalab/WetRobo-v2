"""Verify composed reference reach never skips executor guards, 2026-10-22."""
import json
from pathlib import Path
from types import SimpleNamespace
import sys
sys.path.insert(0,str(Path(__file__).parent))
from reach_reference import reach_reference


def test_one_reference_preview_one_guarded_execution(tmp_path,monkeypatch):
    calls=[]
    def runner(command,**kw):
        calls.append(command)
        out=Path(command[command.index('--output')+1]);out.mkdir()
        if 'capture_views.py' in command[1]:
            data={'frames':[{'camera':'side','observation':str(out/'side')}]}
        elif 'audit_fixture_pose.py' in command[1]:
            assert '--defer-path-to-executor' in command
            (out/'candidate.json').write_text(json.dumps({'plan':{'valid':True}}))
            return SimpleNamespace(returncode=0)
        else:
            assert command[1].endswith('move_reviewed.py') and '--execute' in command
            data={'motion_commanded':True,'path':{'ok':True},'audit':{'ok':True}}
        (out/'report.json').write_text(json.dumps(data));return SimpleNamespace(returncode=0)
    monkeypatch.setattr('reach_reference.subprocess.run',runner)
    result=reach_reference(hub_root=tmp_path,arm='arm',camera='side',reference=tmp_path,
         output=tmp_path/'run',fixture_boxes=[[0,0,.2,.2],[.3,.3,.5,.5]],scene_review='Reviewed')
    assert len(calls)==3 and result['motion_commanded'] and result['path']['ok'] and result['audit']['ok']


def test_reference_failure_never_dispatches(tmp_path,monkeypatch):
    calls=[]
    def runner(command,**kw):
        calls.append(command)
        if 'capture_views.py' in command[1]:
            out=Path(command[command.index('--output')+1]);out.mkdir()
            (out/'report.json').write_text(json.dumps({'frames':[{'camera':'side','observation':str(out/'side')}]}))
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=1)
    monkeypatch.setattr('reach_reference.subprocess.run',runner)
    result=reach_reference(hub_root=tmp_path,arm='arm',camera='side',reference=tmp_path,
         output=tmp_path/'run',fixture_boxes=[[0,0,.2,.2],[.3,.3,.5,.5]],scene_review='Reviewed')
    assert len(calls)==2 and not result['motion_commanded'] and result['status']=='review_required'
