"""Test action-to-raw-pixel handoff without an arm, camera or hub service."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
import grasp_from_above as grasp


def frame(tmp_path, camera, value, name):
    raw = tmp_path/(name+'.png')
    Image.fromarray(np.full((6, 8, 3), value, dtype=np.uint8)).save(raw)
    return dict(camera=camera, raw=str(raw), frame_unix_s=float(value))


@pytest.mark.parametrize('camera,box', [('head', [1, 2, 5, 5]), ('side', None)])
def test_save_uses_post_action_pixels_and_reuses_lower_renderer(tmp_path, monkeypatch, camera, box):
    before = dict(frames=[frame(tmp_path, camera, 10, 'before')],
                  snapshot={'url': 'https://example.test/before'})
    after = dict(frames=[frame(tmp_path, camera, 90, 'after')],
                 snapshot={'url': 'https://example.test/after'})
    before_path = tmp_path/'views.json'
    before_path.write_text(json.dumps(before))
    calls = []
    renderer = grasp.render_alignment_detail
    def render(*args, **kwargs):
        calls.append(args[0])
        return renderer(*args, **kwargs)
    monkeypatch.setattr(grasp, 'render_alignment_detail', render)
    monkeypatch.setattr(grasp.HubAlignmentAdapter, 'publish_detail',
                        staticmethod(lambda image: 'https://example.test/'+Path(image).name))
    session = grasp.TopGrasp(hub_root=tmp_path, arm='unused', camera=camera,
        run=tmp_path/'run', face_detail_box=box, face_detail_scale=3)
    receipt = dict(status='closed_unverified', hardware_motion=True,
                   review_views=str(before_path), postclose_views=after,
                   snapshot=before['snapshot'])
    result = session._save(receipt)
    detail = result['review_detail']
    assert detail['source_image'] == after['frames'][0]['raw']
    assert detail['source_stage'] == 'postclose_views'
    assert detail['frame_unix_s'] == 90
    assert result['snapshot'] == after['snapshot']
    assert detail['url'].startswith('https://example.test/')
    with Image.open(detail['image']) as image:
        assert image.size == ((12, 9) if box else (24, 18))
        assert np.asarray(image).min() == np.asarray(image).max() == 90
    session._save(receipt)
    assert len(calls) == 1
    # Same path with changed pixels cannot retrieve an old cached crop.
    Image.fromarray(np.full((6, 8, 3), 120, dtype=np.uint8)).save(after['frames'][0]['raw'])
    refreshed = session._save(receipt)['review_detail']
    assert len(calls) == 2
    assert refreshed['source_sha256'] != detail['source_sha256']
    assert refreshed['image'] != detail['image']
    saved = json.loads((session.directory/'receipt.json').read_text())
    assert saved['status'] == 'closed_unverified'
    assert saved['hardware_motion'] is True


def test_missing_postclose_overview_does_not_return_preclose_snapshot(tmp_path, monkeypatch):
    monkeypatch.setattr(grasp.HubAlignmentAdapter, 'publish_detail',
                        staticmethod(lambda image: 'https://example.test/detail'))
    session = grasp.TopGrasp(hub_root=tmp_path, arm='unused', camera='head', run=tmp_path/'run')
    receipt = dict(status='closed_unverified', snapshot={'url': 'stale-before'},
                   postclose_views=dict(frames=[frame(tmp_path, 'head', 90, 'after')]))
    result = session._save(receipt)
    assert 'snapshot' not in result
    assert result['review_detail']['source_stage'] == 'postclose_views'


@pytest.mark.parametrize('views_key', ['review_views', 'multiview'])
def test_new_review_frame_replaces_old_detail_and_missing_frame_is_explicit(tmp_path, monkeypatch, views_key):
    monkeypatch.setattr(grasp.HubAlignmentAdapter, 'publish_detail',
                        staticmethod(lambda image: 'https://example.test/detail'))
    session = grasp.TopGrasp(hub_root=tmp_path, arm='unused', camera='head', run=tmp_path/'run')
    receipt = dict(status='needs_contact_review')
    receipt[views_key] = dict(frames=[frame(tmp_path, 'head', 20, 'first')])
    first = session._save(receipt)['review_detail']
    assert first['source_stage'] == views_key
    receipt[views_key] = dict(frames=[frame(tmp_path, 'head', 30, 'second')])
    second = session._save(receipt)['review_detail']
    assert second['image'] != first['image']
    receipt[views_key] = dict(frames=[])
    result = session._save(receipt)
    assert result['review_detail']['status'] == 'error'
    assert 'image' not in result['review_detail']
    assert result['status'] == 'needs_contact_review'


def test_publication_failure_retains_local_evidence(tmp_path, monkeypatch):
    def offline(image):
        raise RuntimeError('offline')
    monkeypatch.setattr(grasp.HubAlignmentAdapter, 'publish_detail', staticmethod(offline))
    detail = grasp.render_review_detail(dict(frames=[frame(tmp_path, 'head', 30, 'source')]),
        camera='head', box=None, scale=1, output=tmp_path/'details')
    assert detail['status'] == 'rendered'
    assert Path(detail['image']).is_file()
    assert detail['publication_error'] == 'RuntimeError: offline'
    monkeypatch.setattr(grasp.HubAlignmentAdapter, 'publish_detail',
                        staticmethod(lambda image: 'https://example.test/recovered'))
    retried = grasp.render_review_detail(dict(frames=[dict(camera='head',
        raw=detail['source_image'],frame_unix_s=30.)]),
        camera='head',box=None,scale=1,output=tmp_path/'details')
    assert retried['image']==detail['image']
    assert retried['url']=='https://example.test/recovered'
    assert 'publication_error' not in retried
