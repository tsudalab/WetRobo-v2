"""Review expected support arrival against observed load onset, 2026-10-17.

No hardware or force inference. Inputs must come from the pre-descent support
prediction and measured descent/load trace; this checks their correspondence,
not whether a load was caused by the object, finger, or another obstruction.
"""
import math


def evaluate_contact_timing(review):
    """Reject early, absent, late, or retrospectively fitted contact evidence."""
    keys = ('expected_descent_min_m', 'expected_descent_max_m',
            'observed_load_onset_descent_m', 'prediction_time_s', 'load_onset_time_s')
    if any(type(review.get(k)) not in (int, float) or
           not math.isfinite(review[k]) for k in keys):
        return {'matched': False, 'reason': 'missing_or_invalid_measurement'}
    low, high = review['expected_descent_min_m'], review['expected_descent_max_m']
    if not 0 <= low <= high or review['prediction_time_s'] >= review['load_onset_time_s']:
        return {'matched': False, 'reason': 'invalid_or_retrospective_prediction'}
    if review.get('gripper_remained_closed') is not True:
        return {'matched': False, 'reason': 'closed_grip_not_established'}
    for key in ('prediction_evidence', 'descent_load_trace', 'uncertainty_basis'):
        if not isinstance(review.get(key), str) or not review[key].strip():
            return {'matched': False, 'reason': 'missing_' + key}
    observed = review['observed_load_onset_descent_m']
    reason = 'early_obstruction_candidate' if observed < low else (
        'late_contact_mismatch' if observed > high else 'timing_matches')
    return {'matched': reason == 'timing_matches', 'reason': reason,
            'support_confirmed': False,
            'limitation': 'Reviewed input correspondence only; footprint and object-versus-finger support still require separate evidence.'}
