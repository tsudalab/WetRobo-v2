"""Plot recorded arm-load stop evidence (not a motion simulation), 2026-10-10."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

sys.path.insert(0, '/home/user/src/google/wetrobo-hub')
from hub import identity, registry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('motion_log', type=Path)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.motion_log.read_text().splitlines()]
    values = [row for row in rows if 'torque_Nm' in row]
    times = np.array([row['unix_s'] for row in values])
    torque = np.array([row['torque_Nm'] for row in values])
    times -= times[0]
    fig, axis = plt.subplots(figsize=(10, 5))
    for joint in range(6):
        axis.plot(times, torque[:, joint], label=f'Joint {joint + 1}', linewidth=1.4)
    axis.set(xlabel='Seconds from this segment baseline', ylabel='Measured joint torque (Nm)',
             title='Actual arm-load readings: descent stopped before finger closure')
    axis.axvline(times[-1], color='red', linestyle='--', label='Load stop / measured-pose hold')
    axis.legend(ncol=4)
    axis.grid(alpha=.2)
    fig.tight_layout()
    target = Path(__file__).with_name(args.motion_log.name + '-load.jpg')
    fig.savefig(target, dpi=130)
    folder = registry.ROOT / 'state/analysis' / identity.current_member()
    folder.mkdir(parents=True, exist_ok=True)
    fig.savefig(folder / target.name, dpi=130)
    wrist = np.abs(torque[:, 4])
    recent = times >= times[-1] - 1.
    summary = {'log': str(args.motion_log), 'samples': len(values),
               'wrist_absolute_load_change_last_second_Nm': float(wrist[-1] - wrist[recent][0]),
               'finger_closure_commanded': False,
               'caution': 'Arm torque is a contact proxy, not finger pressure or proof of table contact.',
               'image_url': f'{registry.MONITOR_URL}/analysis/{identity.current_member()}/{target.name}'}
    target.with_suffix('.json').write_text(json.dumps(summary, indent=2) + '\n')
    print(json.dumps(summary, indent=2))


if __name__ == '__main__':
    main()
