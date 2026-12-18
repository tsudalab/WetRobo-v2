"""Synthetic read-only timing-analysis checks; validated 2026-10-12."""
from analyze_run import analyze


def test_timing_bracket_and_command_duration():
    report = analyze([
        {"phase": "gripper_feedback", "unix_s": 10., "gripper_ratio": .8},
        {"phase": "gripper_command", "unix_s": 10.1, "ratio": .8},
        {"phase": "gripper_feedback", "unix_s": 10.6, "gripper_ratio": .4},
        {"phase": "gripper_command", "unix_s": 11.1, "ratio": 0.},
        {"phase": "gripper_feedback", "unix_s": 11.2, "gripper_ratio": .04},
        {"phase": "gripper_feedback", "unix_s": 12., "gripper_ratio": .02},
        {"phase": "gripper_complete", "unix_s": 12.1, "result": {"command_ramp_elapsed_s": 1.1}},
    ])
    assert report["first_to_last_command_elapsed_s"] == 1.
    assert report["measured_direction"] == "close"
    assert report["end_measured_ratio"] == .02
    bracket = report["time_to_90_percent_of_measured_travel"]["crossing_bracket_s_after_first_command"]
    assert abs(bracket[0] - .5) < 1e-9
    assert abs(bracket[1] - 1.1) < 1e-9
    assert report["completed"]


def test_unchanged_encoder_is_not_a_timing_success():
    report = analyze([
        {"phase": "gripper_feedback", "unix_s": 10., "gripper_ratio": .8},
        {"phase": "gripper_command", "unix_s": 10.1, "ratio": 0.},
        {"phase": "gripper_feedback", "unix_s": 11., "gripper_ratio": .8},
        {"phase": "fault", "unix_s": 11.1, "error": "no response"},
    ])
    assert report["time_to_90_percent_of_measured_travel"] is None
    assert report["measured_direction"] == "stationary"
    assert not report["completed"]
    assert report["faults"] == ["no response"]
