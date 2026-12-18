"""Where a standing body is taken: offline, no robot and no numpy."""
import body_hold as api


def test_default_is_low_on_the_body_and_measured_each_run():
    # The flask of 2026-12-11: its cap top measured 85.1 mm above the table.
    hold = api.body_hold(.0851)
    assert round(hold['height_above_support_m'], 4) == .0255
    assert hold['fraction_of_body'] == .3 and hold['source'] == 'fraction'
    # A taller object measured on another day gets a proportionally higher hold.
    assert round(api.body_hold(.12)['height_above_support_m'], 4) == .036


def test_the_run_in_the_video_is_reported_as_past_half_the_body():
    # hold_body_approach.json asked for 40 mm below the cap. It still works,
    # and now says where it lands: 45 mm up, 0.53 of the body.
    hold = api.body_hold(.0851, below_top_m=.04)
    assert round(hold['height_above_support_m'], 4) == .0451
    assert hold['fraction_of_body'] == .53 and hold['source'] == 'below_top'
    assert hold['default_fraction'] == .3


def test_an_explicit_measured_height_or_share_is_used_as_given():
    explicit = api.body_hold(.0851, height_m=.02, below_top_m=.04)
    assert explicit['height_above_support_m'] == .02 and explicit['source'] == 'height'
    asked = api.body_hold(.0851, fraction=.4)
    assert round(asked['height_above_support_m'], 4) == .034
    assert asked['asked_fraction'] == .4 and asked['default_fraction'] == .3


def test_sentence_states_the_height_and_the_share():
    assert api.sentence(api.body_hold(.0851)) == (
        'hold 25.5 mm above the support, 30% of the body\'s measured 85.1 mm')
    assert 'explicit below_top' in api.sentence(api.body_hold(.0851, below_top_m=.04))
    # An unmeasured top (a flat-lying body, nothing above the support) is said
    # so rather than divided by.
    assert api.body_hold(0.)['fraction_of_body'] is None
