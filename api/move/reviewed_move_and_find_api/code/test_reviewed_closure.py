"""Bounded retained-contact continuation tests, introduced 2026-10-22."""
import math
from turn_supported_cap import reviewed_closure_matches


def test_reviewed_inward_settling_requires_all_evidence():
    previous = {'after': {'gripper_ratio': .6271}}
    review = dict(both_pads_on_cap=True, bottle_supported=True,
                  aperture_settling_review='Current images retain opposing cap contact.')
    assert reviewed_closure_matches(.6257, .6414, previous, review)
    for missing in review:
        incomplete = {k: v for k, v in review.items() if k != missing}
        assert not reviewed_closure_matches(.6257, .6414, previous, incomplete)
    assert not reviewed_closure_matches(.6257, .6414, None, review)


def test_original_closure_bounds_cumulative_drift_and_rejects_opening():
    review = dict(both_pads_on_cap=True, bottle_supported=True, aperture_settling_review='Reviewed')
    for current, prior in ((.620, .621), (.657, .656), (.625, .64), (math.nan, .627)):
        assert not reviewed_closure_matches(current, .6414, {'after': {'gripper_ratio': prior}}, review)
    assert reviewed_closure_matches(.6214, .6414, {'after': {'gripper_ratio': .627}}, review)


def test_default_unchanged():
    assert reviewed_closure_matches(.6314, .6414, None, {})
    assert not reviewed_closure_matches(.63139, .6414, None, {})
