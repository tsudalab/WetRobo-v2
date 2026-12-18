"""Slide release for flask-level-grasp. Unlike timed-gripper-close (Arm.grip(duration_s=...))
or flask-cycles, permits an immediate release request from a slide camera during closure.
Uses the same public ramp_and_settle with Arm.grip. watch-task-brightness cannot detect slide.
"""
import time,threading
from survey import np,cv2,dump,read
from study import rack,vision
from hub.gripper_motion import ramp_and_settle
from hub.motion import grasp_verdict

def watch_frame(camera="side"):
    f=vision.rgb_snapshot(camera)
    turns=read(vision.FRAMES/(camera+".json")).get('display_rotated_cw_deg',0)//90
    return f.unix_s,np.ascontiguousarray(np.rot90(f.rgb,-turns))

def watch_preview(d):
    _,im=watch_frame()
    cv2.imwrite(str(d/'watch.jpg'),im[:,:,::-1])

def watch_shift(initial,now,uv,half=7):
    result=rack.follow(initial,uv,now,uv,patch_px=half,search_px=14)
    result['shift_px']=float(np.linalg.norm(np.subtract(result['uv'],uv)))
    return result

def close(a,d,review,opening,target,duration=1.,slide_px=3.,score=.55):
    """Observe a visible end of the flask during the ramp. Release on shift or lost view."""
    camera=review.get('watch_camera','side')
    uv=review['watch'];stamp,ref=watch_frame(camera);frames=[];samples=[]
    alarm=threading.Event();done=threading.Event()
    def watch():
        last=stamp
        try:
            while not done.is_set():
                ts,im=watch_frame(camera)
                if ts<=last:
                    time.sleep(.009);continue
                last=ts
                r=watch_shift(ref,im,uv,review.get('half',7))
                r.update(time=time.time(),frame_time=ts)
                if r['shift_px']>=slide_px or r['score']<score: alarm.set()
                samples.append(r);frames.append(im)
        except Exception as e:
            alarm.set();samples.append(dict(error=str(e)))
    class Slide(Exception):pass
    def observe(phase):
        if alarm.is_set():raise Slide
        return a.gripper()
    def send(v):
        if alarm.is_set():raise Slide
        a.grip(v,settle_s=0.)
    observer=threading.Thread(target=watch,daemon=True)
    start=time.time();observer.start()
    try:
        report=ramp_and_settle(a.gripper(),target,duration,.5,send,observe)
        report.update(grasp_verdict(a,report['measured'],target))
        report['released']=False
    except Slide:
        release=time.time()
        a.grip(opening)
        report=dict(released=True,release_time=release,grasp='slide alarm')
    finally:
        done.set();observer.join()
    report.update(start=start,baseline_time=stamp,watch=uv,samples=samples)
    dump(d/'close.json',report)
    x,y=uv
    for i,im in enumerate([ref]+frames):
        cv2.imwrite(str(d/f'watch{i:03d}.jpg'),im[y-55:y+55,x-96:x+96,::-1])
    print('close',report.get('jaw_width_mm'),report.get('grasp'),len(samples),'frames',flush=True)
    return report

