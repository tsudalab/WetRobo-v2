"""Recover an interrupted setup after confirming baseline-only logs and unchanged staging.

2026-12-16. Use flask.continue_at_hover directly if the hover was already sent.
This entry calls the original precision.corrected hover once with the saved inputs.
"""
from flask import Arm, Path, read, np, corrected, continue_at_hover, move, image, grip, finish_open, dump, write_csv
import sys

if __name__ == '__main__':
    d = Path(sys.argv[1])
    a = Arm('arm4')
    target = read(d/'request.json')['target']
    if '--return' in sys.argv:
        # Only after reviewing the retained object and a baseline-only return log.
        intent = d/'replace-intent.json'
        if intent.exists():
            points = read(intent)['points']
            intent.rename(d/'baseline-only-return.json')
        else:
            # Interrupted during lift exposure, before the return was requested.
            image(a, d, read(d/'request.json')['row']['camera'], 'lift')
            lo = read(d/'closed/pose.json')
            up = read(d/'lift/pose.json')
            drift = np.subtract(up['tip'], lo['tip'])[:2]
            points = [(lo['tip'] - np.r_[drift, 0.], lo['axis'])]
        move(a, d, 'replace', points, 2.8)
        image(a, d, read(d/'request.json')['row']['camera'], 'back')
        grip(a, d, 'release', target['opening'])
        finish_open(a, d)
        r = read(d/'trial.json')
        r['recovery'] = 'Interrupted before return motion, still at lift. Completed saved return and release once.'
        dump(d/'trial.json', r)
        write_csv(d.parent)
        sys.exit()
    high = np.array(read(d/'localization.json')['point']) + [0, 0, target['pre']]
    (d/'hover.intent.json').rename(d/'baseline-only.intent.json')
    corrected(a, d, 'hover', high, read(d/'feedforward.json')['hover'])
    continue_at_hover(a, d)
