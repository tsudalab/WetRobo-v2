"""Synthetic release-gate regressions, not robot measurements."""
from contact_timing import evaluate_contact_timing


def evidence(**changes):
    return dict(expected_descent_min_m=.03, expected_descent_max_m=.04,
                observed_load_onset_descent_m=.035, prediction_time_s=1.,
                load_onset_time_s=2., gripper_remained_closed=True,
                prediction_evidence='synthetic plan', descent_load_trace='synthetic trace',
                uncertainty_basis='synthetic interval') | changes


def test_match_is_not_support_proof():
    result = evaluate_contact_timing(evidence())
    assert result['matched'] and not result['support_confirmed']


def test_early_obstruction():
    assert not evaluate_contact_timing(evidence(observed_load_onset_descent_m=.01))['matched']


def test_late_or_missing_load():
    for value in (.06, None, float('nan')):
        assert not evaluate_contact_timing(evidence(observed_load_onset_descent_m=value))['matched']


def test_posthoc_prediction_or_open_grip():
    assert not evaluate_contact_timing(evidence(prediction_time_s=3.))['matched']
    assert not evaluate_contact_timing(evidence(gripper_remained_closed=False))['matched']
