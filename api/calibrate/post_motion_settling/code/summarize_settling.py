"""Summarize measured waits and held-out gate results; first used 2026-10-16.

Replays the gate on training recordings but labels that distinctly from online
selection. Saves a portable plot and JSON; never commands the robot.
"""
import argparse
import json
from pathlib import Path
import shutil
import numpy as np
from settling import SettledFrameGate


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--run',type=Path,required=True)
    p.add_argument('--trials',nargs='+',required=True);p.add_argument('--publish-dir',type=Path)
    a=p.parse_args();results=[];curves=[];comparisons=[]
    for name in a.trials:
        root=a.run/name/'settling'
        capture=json.loads((root/'report.json').read_text())
        analysis=json.loads((root/'analysis.json').read_text())
        rows=[json.loads(s) for s in (root/'samples.jsonl').read_text().splitlines()]
        selected=capture.get('selected_frame');online=selected is not None
        if selected is None:
            gate=SettledFrameGate(capture['hold_completed_s'],stable_s=1.)
            for row in rows:
                if gate.observe(row):selected=dict(image=row['image'],elapsed_s=row['elapsed_s']);break
        if selected is None:raise RuntimeError(f'No settled frame: {name}')
        later=[r for r in analysis['samples'] if r['elapsed_s']>=selected['elapsed_s']-1e-6]
        worst=max(r['visual_p95_px'] for r in later);joint=max(r['joint_error_rad'] for r in later)
        entry=dict(trial=name,selection='online held-out' if online else 'offline replay of training data',
                   selected_s=selected['elapsed_s'],selected_image=selected['image'],
                   max_subsequent_visual_p95_px=worst,max_subsequent_joint_error_rad=joint,
                   observed_until_s=analysis['observation_end_s'],
                   passed=worst<=analysis['pixel_tolerance'] and joint<=analysis['joint_tolerance_rad'],
                   first_observed_stable_s=analysis['earliest_observed_stable_s'],
                   three_frame_eligible_s=analysis['earliest_three_frame_stable_s'])
        results.append(entry);curves.append(analysis['samples'])
        for window in (.25,.5,.75,1.,1.5,2.):
            gate=SettledFrameGate(capture['hold_completed_s'],stable_s=window)
            picked=None
            for row in rows:
                if gate.observe(row):picked=row;break
            later=[] if picked is None else [r for r in analysis['samples'] if r['elapsed_s']>=picked['elapsed_s']-1e-6]
            comparisons.append(dict(trial=name,stable_window_s=window,
                selected_s=None if picked is None else picked['elapsed_s'],
                passed=bool(later) and all(r['visual_p95_px']<=.5 and r['joint_error_rad']<=.0008 for r in later),
                evaluation='offline replay; joint window and three-publication minimum'))
            if window==.5:
                entry['adopted_policy_selected_s']=picked['elapsed_s'] if picked else None
                entry['adopted_policy_max_visual_p95_px']=max(r['visual_p95_px'] for r in later) if later else None
                entry['adopted_policy_passed']=comparisons[-1]['passed']
    report=dict(trials=results,window_comparisons=comparisons,all_passed=all(r['passed'] for r in results),
                adopted_stable_window_s=.5,joint_tolerance_rad=.0008,visual_validation_tolerance_px=.5,
                decision='Half a second of measured joint stability, then a newer image publication, with at least three post-hold publications; reset the window after drift; reject stale/frozen data',
                policy_selection='0.5s window reduced wait versus 1s with no criterion failures in four physical recordings. 0.25s saved time in only one trial; 0.5s spans two typical camera intervals. Shortened gate evaluated offline on all four recordings, not a new set of online motion trials.',
                scope='Four empty-gripper translations in the inspected free region; not loaded objects, all wrist orientations, another robot or sensor exposure latency',
                optimization_limit='All earliest available images were already within tolerance; physical settling minimum was not resolved. Adopted wait provides observed multi-frame confirmation, not a proven global optimum.')
    (a.run/'summary.json').write_text(json.dumps(report,indent=2)+'\n')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(9,4.5))
    for r,c in zip(results,curves):
        line,=ax.plot([s['elapsed_s'] for s in c],[s['visual_p95_px'] for s in c],label=f"{r['trial']}: gate {r['adopted_policy_selected_s']:.2f}s (replayed)")
        ax.axvline(r['adopted_policy_selected_s'],color=line.get_color(),ls=':',alpha=.5)
    ax.axhline(.5,color='red',ls='--',label='Test criterion: 0.5 px')
    ax.set(xlabel='Seconds after hold returned (host publication time)',ylabel='Tool displacement p95 from late reference (px)',
           title='Post-motion camera settling: four empty-gripper trials',ylim=(0,.55))
    ax.legend(fontsize=8);fig.tight_layout();fig.savefig(a.run/'settling-comparison.png');plt.close(fig)
    if a.publish_dir:
        shutil.copyfile(a.run/'settling-comparison.png',a.publish_dir/'settling-comparison.png')
        for name in a.trials:shutil.copyfile(a.run/name/'settling/tracked_tool.jpg',a.publish_dir/f'settling-{name}-tracks.jpg')
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
