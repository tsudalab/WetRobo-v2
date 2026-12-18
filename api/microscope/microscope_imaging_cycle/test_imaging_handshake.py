"""Exercise the real hub handshake on isolated files; never request real imaging.

First regression2026-10-28: done(sample='other') previously completed a waiting
sample and wait_done then returned true. No arm/camera service is imported.
Run with PYTHONPATH pointing at the runtime hub root.
"""
import pytest
from hub import imaging


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(imaging, 'STATE', tmp_path/'imaging.json')
    monkeypatch.setattr(imaging, 'LOG', tmp_path/'imaging.jsonl')
    return imaging


def test_other_sample_completion_does_not_release_waiter(isolated):
    request = isolated.request('sample-A', by='offline-test')
    isolated.done('sample-B')
    assert isolated.status()['state'] == 'waiting'
    assert isolated.wait_done(timeout_s=0, request_id=request['id'])['done'] is False
    isolated.done('sample-A')
    assert isolated.wait_done(timeout_s=0, request_id=request['id'])['done'] is True


def test_unnamed_pc_completion_remains_compatible(isolated):
    request = isolated.request('sample-A')
    isolated.done()
    assert isolated.wait_done(timeout_s=0, request_id=request['id'])['done'] is True


def test_legacy_wrong_done_state_is_not_accepted(isolated):
    request = isolated.request('sample-A')
    isolated._write(dict(request, state='done', sample_mismatch='sample-B'))
    result = isolated.wait_done(timeout_s=0, request_id=request['id'])
    assert result['done'] is False
    assert result['reason'] == 'completion named a different sample'


def test_old_completion_cannot_complete_new_request(isolated, monkeypatch):
    monkeypatch.setattr(imaging.time, 'time', lambda: 1000.)
    old = isolated.request('old')
    isolated.done('old')
    monkeypatch.setattr(imaging.time, 'time', lambda: 1001.)
    new = isolated.request('new')
    assert new['id'] != old['id']
    assert isolated.wait_done(timeout_s=0, request_id=old['id'])['done'] is False
    assert isolated.wait_done(timeout_s=0, request_id=new['id'])['done'] is False


def test_combined_timeout_resume_does_not_request_again(isolated, monkeypatch):
    pending = isolated.request_and_wait('sample-A', by='offline-test', timeout_s=0)
    assert pending['done'] is False
    rid = pending['request']['id']
    isolated.done('sample-A')
    monkeypatch.setattr(isolated, 'request', lambda *a, **k: pytest.fail('resume re-requested imaging'))
    resumed = isolated.request_and_wait('sample-A', timeout_s=0, request_id=rid)
    assert resumed['done'] is True
    assert resumed['wait']['request'] == rid
    assert resumed['requested_now'] is False


def test_combined_resume_never_adopts_replacement(isolated, monkeypatch):
    monkeypatch.setattr(imaging.time, 'time', lambda: 1000.)
    pending = isolated.request_and_wait('sample-A', timeout_s=0)
    monkeypatch.setattr(imaging.time, 'time', lambda: 1001.)
    replacement = isolated.request('sample-B')
    isolated.done('sample-B')
    result = isolated.request_and_wait('sample-A', timeout_s=0,
                                      request_id=pending['request']['id'])
    assert result['done'] is False
    assert result['wait']['reason'] == 'a newer request replaced this one'
    assert isolated.status()['id'] == replacement['id']


def test_combined_resume_reports_wrong_sample(isolated):
    pending = isolated.request('sample-A')
    isolated.done('sample-A')
    result = isolated.request_and_wait('sample-B', timeout_s=0, request_id=pending['id'])
    assert result['done'] is False
    assert result['wait']['reason'] == 'sample does not match the imaging request'
