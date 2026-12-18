"""Measure post-hold visual and encoder settling; first trial 2026-10-16.

No motion commands. Frames carry host publication times, NOT sensor exposure
times. Keep individual frames and fresh readback so waiting policies can be
audited. Thresholds are experiment criteria, not hardware accuracy guarantees.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import cv2
import numpy as np
from PIL import Image


class SettledFrameGate:
    """Half-second window plus three new frames; measured on four empty moves."""
    def __init__(self, after_s, stable_s=.5, tolerance_rad=.0008):
        self.after_s=after_s;self.stable_s=stable_s;self.tolerance_rad=tolerance_rad
        self.anchor=None;self.stable_since=None;self.confirmed_s=None
        self.frames=set();self.hashes=set();self.previous_frame=None

    def observe(self, row):
        q0=np.array(row['q_before']);q1=np.array(row['q_after'])
        if not np.isfinite(q0).all() or not np.isfinite(q1).all():
            raise RuntimeError('Non-finite joint feedback')
        if self.anchor is None:
            self.anchor=q0;self.stable_since=max(self.after_s,row['read_start_s'])
        if max(np.max(np.abs(q0-self.anchor)),np.max(np.abs(q1-self.anchor)))>self.tolerance_rad:
            self.anchor=q1;self.stable_since=row['read_end_s'];self.confirmed_s=None
        elif row['read_end_s']-self.stable_since>=self.stable_s and self.confirmed_s is None:
            self.confirmed_s=row['read_end_s']
        fresh=0<=row['age_s']<=1 and row['frame_s']>self.after_s
        new=self.previous_frame is None or row['frame_s']>self.previous_frame
        if fresh and new:
            self.frames.add(row['frame_s']);self.hashes.add(row['rgb_sha256'])
            self.previous_frame=row['frame_s']
        return bool(fresh and new and len(self.frames)>=3 and len(self.hashes)>=2
                    and self.confirmed_s is not None and row['frame_s']>self.confirmed_s)


def wait_capture(arm,camera,after_s=None,timeout_s=15.):
    """Read-only joint settling and newer-publication gate; never commands hold."""
    from hub import vision
    started=time.monotonic();after_s=time.time() if after_s is None else after_s
    gate=SettledFrameGate(after_s)
    while time.monotonic()-started<timeout_s:
        read_start=time.time();q0=arm.q();frame=vision.snapshot(camera);q1=arm.q();read_end=time.time()
        row=dict(read_start_s=read_start,read_end_s=read_end,q_before=q0.tolist(),q_after=q1.tolist(),
                 frame_s=frame.unix_s,age_s=read_end-frame.unix_s,rgb_sha256=hashlib.sha256(frame.rgb.tobytes()).hexdigest())
        if gate.observe(row):
            return frame,dict(after_s=after_s,stable_since_s=gate.stable_since,stable_confirmed_s=gate.confirmed_s,
                              stable_window_s=gate.stable_s,joint_tolerance_rad=gate.tolerance_rad,
                              frame_s=frame.unix_s,post_boundary_frames=len(gate.frames),
                              elapsed_s=time.monotonic()-started,frame_after_boundary_s=frame.unix_s-after_s,
                              timestamp_basis='host publication, not sensor exposure',q_before=row['q_before'],q_after=row['q_after'])
        time.sleep(.05)
    raise RuntimeError('Timed out waiting for stable joints and a newer camera publication')


def record(arm, camera, output, duration_s, hold_completed_s):
    from hub import vision
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    rows = []
    last = None
    gate=SettledFrameGate(hold_completed_s);selected=None
    with (output / 'samples.jsonl').open('w') as log:
        while time.monotonic() - started < duration_s:
            tick = time.monotonic()
            read_start = time.time()
            q0 = arm.q()
            frame = vision.snapshot(camera)
            q1 = arm.q()
            read_end = time.time()
            if frame.unix_s != last:
                index = len(rows)
                name = f'{index:04d}.jpg'
                Image.fromarray(frame.rgb).save(output / name, quality=95)
                row = dict(image=name, frame_s=frame.unix_s,
                           elapsed_s=frame.unix_s-hold_completed_s,
                           read_start_s=read_start, read_end_s=read_end,
                           age_s=read_end-frame.unix_s,
                           q_before=q0.tolist(), q_after=q1.tolist(),
                           rgb_sha256=hashlib.sha256(frame.rgb.tobytes()).hexdigest())
                rows.append(row)
                if gate.observe(row) and selected is None:
                    selected=dict(image=name,frame_s=frame.unix_s,elapsed_s=row['elapsed_s'],
                                  stable_since_s=gate.stable_since,stable_confirmed_s=gate.confirmed_s,
                                  stable_window_s=gate.stable_s)
                log.write(json.dumps(row)+'\n'); log.flush()
                last = frame.unix_s
            time.sleep(max(0., .1-(time.monotonic()-tick)))
    report = dict(hold_completed_s=hold_completed_s, samples=len(rows),
                  selected_frame=selected,
                  requested_duration_s=duration_s, actual_duration_s=time.monotonic()-started,
                  timestamp_basis='host publication; exposure timestamp unavailable')
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    if rows:
        from hub import vision
        metadata=json.loads((vision.FRAMES/f'{camera}.json').read_text())
        im=Image.open(output/rows[-1]['image']).rotate(-metadata.get('display_rotated_cw_deg',0),expand=True)
        im.save(output/'last_upright.jpg')
        im.save(vision.ROOT/'state/analysis/labowner'/f'settling-{output.parent.name}-last.jpg')
    return report


def analyze(a):
    rows = [json.loads(s) for s in (a.input/'samples.jsonl').read_text().splitlines()]
    rows = [r for r in rows if r['elapsed_s'] >= 0 and 0 <= r['age_s'] <= 1]
    if len(rows)<20 or rows[-1]['elapsed_s']-rows[0]['elapsed_s']<5:
        raise RuntimeError('Need at least five seconds of distinct fresh publications')
    images = [cv2.imread(str(a.input/r['image']),cv2.IMREAD_GRAYSCALE) for r in rows]
    h,w = images[-1].shape
    box = np.rint(np.array(a.tool_box)*[w-1,h-1,w-1,h-1]).astype(int)
    x0,y0,x1,y1 = box
    mask = np.zeros((h,w),np.uint8); mask[y0:y1,x0:x1]=255
    points = cv2.goodFeaturesToTrack(images[-1],maxCorners=100,qualityLevel=.02,minDistance=6,mask=mask)
    if points is None or len(points)<12: raise RuntimeError('Too few tool features')
    shifts=[]; valid_counts=[]
    for im in images:
        q,ok,_=cv2.calcOpticalFlowPyrLK(images[-1],im,points,None,winSize=(21,21),maxLevel=3)
        back,bok,_=cv2.calcOpticalFlowPyrLK(im,images[-1],q,None,winSize=(21,21),maxLevel=3)
        valid=(ok.ravel()>0)&(bok.ravel()>0)&(np.linalg.norm((back-points).reshape(-1,2),axis=1)<.5)
        delta=(q-points).reshape(-1,2);delta[~valid]=np.nan
        shifts.append(delta);valid_counts.append(int(valid.sum()))
    shifts=np.array(shifts)
    times=np.array([r['elapsed_s'] for r in rows])
    tail=times>=times[-1]-3
    reference=np.nanmedian(shifts[tail],axis=0)
    distance=np.linalg.norm(shifts-reference,axis=2)
    visual=np.nanquantile(distance,.95,axis=1)
    q=np.array([r['q_after'] for r in rows]); qref=np.median(q[tail],axis=0)
    joint=np.max(np.abs(q-qref),axis=1)
    measured_good=(visual<=a.pixel_tolerance)&(joint<=a.joint_tolerance)&(np.array(valid_counts)>=12)
    first_measured=None
    for i in range(len(rows)):
        if times[-1]-times[i]>=3 and measured_good[i:].all(): first_measured=float(times[i]);break
    good=measured_good.copy()
    good &= np.array([len(set(r['rgb_sha256'] for r in rows[max(0,i-2):i+1]))>=2 for i in range(len(rows))])
    earliest=None
    for i in range(2,len(rows)):
        if times[-1]-times[i]>=3 and good[i:].all(): earliest=float(times[i]);break
    result=dict(input=str(a.input),tool_box_norm=a.tool_box,features=len(points),
                pixel_tolerance=a.pixel_tolerance,joint_tolerance_rad=a.joint_tolerance,
                earliest_observed_stable_s=first_measured,earliest_three_frame_stable_s=earliest,observation_end_s=float(times[-1]),
                median_frame_interval_s=float(np.median(np.diff(times))),
                tail_visual_max_px=float(np.nanmax(visual[tail])),
                tail_joint_max_rad=float(joint[tail].max()),
                samples=[dict(elapsed_s=float(t),visual_p95_px=float(v),joint_error_rad=float(j),
                              tracks=n,passes=bool(g)) for t,v,j,n,g in zip(times,visual,joint,valid_counts,good)],
                limitations='Finite observation, host publication timestamps, tool ROI selected on final frame; no external metric accuracy or exposure latency guarantee')
    (a.input/'analysis.json').write_text(json.dumps(result,indent=2)+'\n')
    im=Image.open(a.input/rows[-1]['image']).convert('RGB')
    from PIL import ImageDraw
    d=ImageDraw.Draw(im);d.rectangle(box.tolist(),outline='cyan',width=2)
    for x,y in points.reshape(-1,2):d.ellipse([x-2,y-2,x+2,y+2],fill='lime')
    im.rotate(-a.rotation,expand=True).save(a.input/'tracked_tool.jpg')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,axes=plt.subplots(2,1,figsize=(8,5),sharex=True)
    axes[0].plot(times,visual);axes[0].axhline(a.pixel_tolerance,color='red',ls='--');axes[0].set_ylabel('Tool drift p95 (px)')
    axes[1].plot(times,joint*1000);axes[1].axhline(a.joint_tolerance*1000,color='red',ls='--');axes[1].set_ylabel('Joint drift (mrad)')
    axes[1].set_xlabel('Seconds after hold returned (host frame time)')
    fig.tight_layout();fig.savefig(a.input/'settling.png');plt.close(fig)
    print(json.dumps({k:v for k,v in result.items() if k!='samples'},indent=2))


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('analyze');a.add_argument('--input',type=Path,required=True)
    a.add_argument('--tool-box',nargs=4,type=float,required=True)
    a.add_argument('--pixel-tolerance',type=float,default=.5);a.add_argument('--joint-tolerance',type=float,default=.0008)
    a.add_argument('--rotation',type=float,default=0)
    args=p.parse_args();analyze(args)

if __name__=='__main__':main()
