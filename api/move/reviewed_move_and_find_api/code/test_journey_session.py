"""Verify that integrated turn accounting requires explicit evidence and is idempotent."""
from copy import deepcopy
import pytest
import journey_session as journal
import turn_and_review as api


def setup_pending(tmp_path, angle=-21.5):
    manifest = tmp_path / 'journey.json'
    journal.save(manifest, dict(outbound_sign=-1, endpoint_tolerance_deg=.5, strokes=[]))
    receipt = tmp_path / 'turn.json'
    journal.save(receipt, dict(motion_attempted=True, profile_restored=True,
                              refusal_report=dict(achieved_angle_deg=angle, reached=False)))
    data = dict(config=dict(journey=str(manifest)))
    result = dict(receipt=str(receipt),
                  rotation=dict(attempted=True, profile_restored=True, achieved_deg=angle),
                  capture=dict(snapshot=dict(source='views.json', url='combined.png'),
                               cameras=[dict(camera=k) for k in ('side', 'head', 'realsense')]))
    journal.result_with_journey(data, result)
    review = dict(journey_credit=dict(receipt=str(receipt), views='views.json',
                  body_corotation_reviewed=True, image_evidence='Body label follows held cap; all panels reviewed.',
                  reviewed_cameras=['side', 'head', 'realsense']))
    return data, result, review, manifest


def test_new_turn_is_pending_not_credited(tmp_path):
    data, result, review, path = setup_pending(tmp_path)
    assert result['journey']['verified']['totals_deg']['outbound'] == 0
    assert result['journey']['pending']['achieved_deg'] == -21.5
    assert not journal.read(path)['strokes']
    journal.credit_reviewed(data, review)
    journal.result_with_journey(data, result := {})
    assert result['journey']['verified']['totals_deg']['outbound'] == 21.5
    assert result['journey']['pending'] is None
    assert journal.read(path)['strokes'][0]['views'] == 'views.json'


@pytest.mark.parametrize('field,value', [
    ('receipt', 'other.json'), ('views', 'old.json'),
    ('body_corotation_reviewed', False), ('image_evidence', ' '),
    ('reviewed_cameras', ['side'])])
def test_wrong_or_missing_visual_evidence_never_credits(tmp_path, field, value):
    data, _, review, path = setup_pending(tmp_path)
    review['journey_credit'][field] = value
    with pytest.raises(ValueError, match='Exact pending'):
        journal.credit_reviewed(data, review)
    assert journal.read(path)['strokes'] == []
    assert data['journey_pending']


def test_missing_capture_cannot_be_approved(tmp_path):
    data, _, review, _ = setup_pending(tmp_path)
    data['journey_pending'].update(views=None, cameras=[])
    review['journey_credit'].update(views=None, reviewed_cameras=[])
    with pytest.raises(ValueError, match='Exact pending'):
        journal.credit_reviewed(data, review)


def test_crash_after_manifest_write_replays_credit_once(tmp_path):
    data, _, review, path = setup_pending(tmp_path)
    old_session = deepcopy(data)
    journal.credit_reviewed(data, review)
    journal.credit_reviewed(old_session, review)
    assert len(journal.read(path)['strokes']) == 1
    assert 'journey_pending' not in old_session


def test_conflicting_crash_recovery_review_is_rejected(tmp_path):
    data, _, review, path = setup_pending(tmp_path)
    old_session = deepcopy(data)
    journal.credit_reviewed(data, review)
    review['journey_credit']['image_evidence'] = 'Contradictory replacement review'
    with pytest.raises(ValueError, match='Conflicting'):
        journal.credit_reviewed(old_session, review)
    assert len(journal.read(path)['strokes']) == 1


def test_return_before_full_outbound_preserves_pending_without_mutation(tmp_path):
    data, _, review, path = setup_pending(tmp_path, angle=30)
    with pytest.raises(ValueError, match='before outbound360'):
        journal.credit_reviewed(data, review)
    assert not journal.read(path)['strokes']
    assert data['journey_pending']


def test_empty_reset_receipt_never_counts(tmp_path):
    data, _, review, path = setup_pending(tmp_path)
    receipt = data['journey_pending']['receipt']
    content = journal.read(receipt)
    content['counts_as_bottle_rotation'] = False
    journal.save(receipt, content)
    with pytest.raises(ValueError, match='Empty reset'):
        journal.credit_reviewed(data, review)
    assert not journal.read(path)['strokes']


def test_final_review_has_no_hardware_dispatch(tmp_path, monkeypatch):
    data, _, review, _ = setup_pending(tmp_path)
    data['last_result'] = dict(capture=dict(snapshot=dict(url='reviewed-image')))
    session, review_path = tmp_path/'session.json', tmp_path/'review.json'
    journal.save(session, data)
    journal.save(review_path, review)
    monkeypatch.setattr(api.subprocess, 'run', lambda *a, **k: pytest.fail('Hardware dispatched'))
    result = api.record_reviewed(session, review_path)
    assert result['hardware_motion'] is False
    assert result['journey']['verified']['totals_deg']['outbound'] == 21.5
    assert result['journey']['pending'] is None
    assert result['capture']['snapshot']['url'] == 'reviewed-image'


def test_unreviewed_pending_blocks_next_dispatch(tmp_path, monkeypatch):
    data, _, _, _ = setup_pending(tmp_path)
    session, review_path = tmp_path/'session.json', tmp_path/'review.json'
    journal.save(session, data)
    journal.save(review_path, {})
    monkeypatch.setattr(api.subprocess, 'run', lambda *a, **k: pytest.fail('Hardware dispatched'))
    with pytest.raises(ValueError, match='Exact pending'):
        api.turn(session, angle_deg=-20, review=review_path)
