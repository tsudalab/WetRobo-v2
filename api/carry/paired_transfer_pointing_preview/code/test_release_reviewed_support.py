"""Offline evidence regression: ambiguous native loads must stay ambiguous."""
from release_reviewed_support import visual_contact_evidence
from release_reviewed_support import opening_arguments
from pathlib import Path
from unittest.mock import Mock


def test_partial_release_tracks_current_object_width():
    arm = Mock()
    arm.state.side_effect = [{'gripper_ratio': .8}, {'gripper_ratio': .3}]
    root = Path(__file__).resolve().parents[2]
    first, source = opening_arguments(arm, workspace_root=root,
        open_remaining_fraction=.4, duration_s=.4, settle_s=.6)
    second, _ = opening_arguments(arm, workspace_root=root,
        open_remaining_fraction=.4)
    assert abs(first['ratio']-.88) < 1e-12
    assert abs(second['ratio']-.58) < 1e-12
    assert source == {'gripper_ratio': .8}
    assert first['duration_s'] == .4 and first['settle_s'] == .6
    arm.grip.assert_not_called()


def test_default_release_still_opens_fully():
    arm = Mock()
    arm.state.return_value = {'gripper_ratio': .45}
    options, _ = opening_arguments(arm, workspace_root=Path(__file__).resolve().parents[2])
    assert options == {'ratio': 1., 'duration_s': 1.}


def test_unclassified_contact_is_not_relabelled_as_support():
    operation = {'status': 'load_event_unclassified',
                 'detector': {'event': {'signed_delta_Nm': [0, .2, .5]},
                              'table_contact_confirmed': False}}
    receipt = {'operation': operation, 'after': {'arm': 'different_arm'}}
    result = visual_contact_evidence(receipt, 'current-contact.json')
    assert result['matched'] is None
    assert result['native_operation'] == operation
    assert result['measured_after'] == receipt['after']
    assert not result['native_operation']['detector']['table_contact_confirmed']


def test_missing_load_record_is_not_synthesized():
    result = visual_contact_evidence({}, 'missing-fields.json')
    assert result['native_operation'] is None
    assert result['matched'] is None


def test_monitored_approach_preserves_warning_without_support_claim():
    receipt = {'stages': {'motion': {'result': {'status': 'needs_image_review'}}},
               'contact_load': {'warning': True}}
    result = visual_contact_evidence(receipt, 'approach.json')
    assert result['native_motion'] == receipt['stages']['motion']
    assert result['contact_load'] == receipt['contact_load']
    assert result['matched'] is None
