"""Require explicit actual-mask evidence before empty reset self classification."""
import pytest
from rewind_empty_wrist import reviewed_self_labels


def test_empty_default_does_not_exclude_targets():
    assert reviewed_self_labels([], {}) == []


@pytest.mark.parametrize('part', [{}, {'robot_part':True},
    {'robot_part':True,'mask_reviewed':True},
    {'robot_part':False,'mask_reviewed':True,'evidence':'target bottle'}])
def test_unreviewed_identity_refused(part):
    with pytest.raises(ValueError):
        reviewed_self_labels(['finger'], {'self_parts':{'finger':part}})


def test_only_explicit_reviewed_labels_forwarded():
    review={'self_parts':{'finger':{'robot_part':True,'mask_reviewed':True,
        'evidence':'Actual mask covers black mounted finger only; cap separate'}}}
    assert reviewed_self_labels(['finger','finger'],review)==['finger']
