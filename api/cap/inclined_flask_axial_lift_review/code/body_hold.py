"""Where to hold a standing container's body while its cap is turned.

2026-12-11, a person in Slack under the "Opening the flask's cap" video:
「あと全体的に胴体を持つ位置がちょっと上すぎると思う」 -- the body grips in that
run sat too high overall. They did. The flask's cap top measured 85.1 mm above
the table (`flask_pipette_third_20261211/standing_cap_arm1_01`), and the holder
was sent 40 mm below the cap (`hold_body_approach.json`,
`body_below_cap_m: 0.04`), so the fingers closed about 45 mm up -- past half the
body, where the shoulder narrows into the neck. That is a long lever for the
cap's torque: the body tips or turns with the cap instead of resisting it, which
is what arm1's aperture trend (31.9 -> 28.8 mm) showed while the cap itself did
not move on its threads. Held low, the fingers sit next to the surface the
object stands on and the turn has almost nothing to lever against.

So the hold is asked for as a **share of the body's own measured height above
what it stands on**, and the share is low. A share travels: on another flask, a
tube, another bench, the run measures the top again and the hold follows it. A
drop below the top does not travel -- 40 mm is half of one object and all of
another.

Nothing here refuses, clamps or limits a motion. It answers "how far up" with a
number and the arithmetic behind it, for the plan, the report and the people
looking at the pictures. A run that measures a reason to hold higher passes its
own fraction or its own height, and that is what it gets.
"""

# Share of the measured top height to take a standing body at. Low, for the
# lever reason above; not a tolerance and not a bound -- callers override it.
BODY_GRIP_FRACTION = 0.3

LOW_HOLD_GUIDANCE = (
    ' Hold the standing body low: about {:.0%} of the way up from what it stands on to its '
    'cap top, not on the neck or the shoulder. A high hold gives the cap\'s turn a lever and '
    'the body tips or turns with the cap instead of resisting it (2026-12-11, a person in '
    'Slack under the opening video: the hold sat at about half the body height and the cap '
    'did not move on its threads). Pick the body landmark there, and say in the review how '
    'far up the fingers actually closed and whether the body stayed still during the turn.'
).format(BODY_GRIP_FRACTION)


def body_hold(top_above_support_m, *, fraction=None, height_m=None, below_top_m=None):
    """How far above its support to take a standing body, and why.

    top_above_support_m: the object's top as measured now, above the surface it
        rests on -- the cap of a standing container, the highest measured point
        of one lying down. Measured each run; never a number copied from one.
    height_m: an explicit measured height above the support, used as given.
    below_top_m: the older way of asking -- a drop from the top. Honoured, and
        reported with the share of the body it actually lands on, so a config
        carried over from another object shows what it does to this one.
    fraction: share of the top height to hold at; BODY_GRIP_FRACTION by default.

    Returns {'height_above_support_m', 'top_above_support_m', 'fraction_of_body',
    'source', 'default_fraction'} -- the height to hold at and the arithmetic
    behind it. It decides nothing else and stops nothing.
    """
    top = float(top_above_support_m)
    if height_m is not None:
        height, source = float(height_m), 'height'
    elif below_top_m is not None:
        height, source = top - float(below_top_m), 'below_top'
    else:
        share = BODY_GRIP_FRACTION if fraction is None else float(fraction)
        height, source = top * share, 'fraction'
    record = dict(height_above_support_m=round(height, 4),
                  top_above_support_m=round(top, 4), source=source,
                  fraction_of_body=round(height/top, 3) if top else None,
                  default_fraction=BODY_GRIP_FRACTION)
    if fraction is not None:
        record['asked_fraction'] = float(fraction)
    return record


def sentence(record):
    """One line for a report or a review request: where this hold sits."""
    share = record.get('fraction_of_body')
    return ('hold {:.1f} mm above the support, {} of the body\'s measured {:.1f} mm'.format(
        record['height_above_support_m']*1000,
        'an unmeasured share' if share is None else '{:.0%}'.format(share),
        record['top_above_support_m']*1000) +
        ('' if record['source'] == 'fraction' else
         ' (asked for as an explicit {})'.format(record['source'])))
