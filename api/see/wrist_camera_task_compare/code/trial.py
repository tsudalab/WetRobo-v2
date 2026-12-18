"""One supervised M or D trial. find_api: bench-camera-accuracy, rack-holes, top-down-reach,
grasp-from-above and native_cartesian_path_capture. Reuse the first unit's paired pixel
registration and wrist model, public paths and grip verdict, and touch-height's observer.
Unlike TopGrasp's multiview review, every picture comes from the one assigned sensor.
"""
import argparse, csv, json, time
from survey import Arm, BASE, Path, CAMS, FITS, camera, ray, plane, proj, norm, path, preview, pose, read, dump, np, cv2, tic, basis, closing
from study import at, touch_height, contact_samples
from score import register, rgb
from hub import vision

def views(t,i):
    # Offsets and tilt differences from a new survey, common to both conditions.
    for j,key in enumerate(('first','second')):
        delta,axis=t[key]
        v=np.array([np.sin(i*2.4+j),np.cos(i*2.4+j),np.sin(i*1.63+j)])
        yield [np.array(t['centre'])+delta+v*t.get('vary',[15,10,12]),
               np.array(axis)+v*t.get('tilt',[.05,.04,0])]
def getcam(d,c):
    return camera(d,CAMS[c],X=read(BASE/'results'/FITS[c]))
def exposure(d,c,i=0):
    return d/(CAMS[c]+str(i)+'.png')
def depth(d,c,uv,task):
    raw=np.load(d/'d4051.npy')
    im=cv2.imread(str(exposure(d,'D',1)))
    x,y=np.rint(uv).astype(int)
    yy,xx=np.indices(raw.shape)
    if task=='hole':
        hue,s,val=cv2.split(cv2.cvtColor(im,cv2.COLOR_BGR2HSV))
        mask=((xx-x)**2+(yy-y)**2<=40**2)&(hue>=95)&(hue<=135)&(s>70)&(val>30)
    else: mask=(abs(xx-x)<=3)&(abs(yy-y)<=3)
    good=mask&vision.valid_depth(raw)
    coverage=good.sum()/mask.sum() if mask.any() else 0.
    if not good.any(): return None,coverage
    o,r=ray(c,uv)
    if task!='hole': return o+r*(1000*np.median(raw[good])/(r@c[0][:3,2])),coverage
    T,f=c[:2]
    v=np.stack([(xx[good]-f.cx)/f.fx,(yy[good]-f.cy)/f.fy,np.ones(good.sum())],axis=1)
    z=T[2,3]+(v@T[2,:3])*1000*raw[good]
    return plane((o,r),np.median(z)),coverage
def localize(folder,cam,task,marks):
    rays=[];pixels=[];quality=[];images=[]
    for name,mark in zip(('a','b'),marks):
        d=folder/name
        im=rgb(exposure(d,cam))
        second=rgb(exposure(d,cam,1))
        uv,ncc=register(im,second,mark)
        c=getcam(d,cam)
        rays.append(ray(c,uv));pixels.append(uv);quality.append(ncc)
        out=cv2.cvtColor(second,cv2.COLOR_RGB2BGR)
        cv2.drawMarker(out,tuple(np.rint(uv).astype(int)),(0,255,255),cv2.MARKER_CROSS,23,2)
        images.append(out)
    cv2.imwrite(str(folder/'marks.jpg'),np.hstack(images))
    stereo,gap=tic.meet(rays)
    pt=stereo;direct=fraction=None;method='colour stereo'
    if cam=='D':
        direct,fraction=depth(folder/'a',getcam(folder/'a',cam),pixels[0],task)
        if task!='clear' and fraction>=.5 and direct is not None and abs(direct[2]-stereo[2])<=10:
            pt=direct;method='depth'
    data=dict(uv=pixels,ncc=quality,stereo=stereo,gap=gap,depth=direct,fraction=fraction,point=pt,method=method)
    dump(folder/'localization.json',data)
    print(method,pt.round(2),'stereo',stereo.round(2),'gap',round(gap,2),'depth',None if direct is None else direct.round(2),'coverage',fraction,flush=True)
    return pt

def move(a,d,name,points,seconds):
    goals,kw=path(a,points)
    dump(d/(name+'-intent.json'),dict(points=points,start=pose(a),time=time.time()))
    r=a.move_path(goals,duration_s=seconds,**kw)
    p=pose(a)
    dump(d/(name+'.json'),dict(receipt=r,end=p,time=time.time()))
    print(name,p['tip'].round(1),p['axis'].round(2),r['status'],r['stream'].get('watch_stop',''),flush=True)
    return r
def image(a,d,c,name,n=1):
    if name in ("a","b","pre","lift","back","after","closed"): time.sleep(1.4)
    at(a,d/name,[CAMS[c]],n)
    return read(d/name/'pose.json')
def grip(a,d,name,ratio):
    r=a.grip(ratio)
    dump(d/(name+'.json'),r)
    print(name,r,flush=True)
    return r
def waitfile(f):
    print('Review',f,flush=True)
    while not f.exists():time.sleep(.3)
    return read(f)
def picture_sheet(d,c):
    stack=[]
    for name in ('pre','down','closed','lift','back','after'):
        f=exposure(d/name,c)
        if not f.exists(): continue
        im=cv2.imread(str(f))
        im=cv2.resize(im,(360,round(360*im.shape[0]/im.shape[1])))
        cv2.putText(im,name,(9,25),0,.68,(0,255,255),2)
        stack.append(im)
    if not stack:return
    while len(stack)%3:stack.append(np.zeros_like(stack[0]))
    cv2.imwrite(str(d/'review.jpg'),np.vstack([np.hstack(stack[i:i+3]) for i in range(0,len(stack),3)]))
def record(root,row):
    dump(root/row['id']/'trial.json',row)
    with (root/'attempts.jsonl').open('a') as f:f.write(json.dumps(read(root/row['id']/'trial.json'))+'\n')
    write_csv(root)
def write_csv(root):
    fields='id task camera success note method gap fraction width_mm lift_mm min_z deck_delta xy_mm landing_mm reference point cam_error goal before endpoint travel motion_error slide_release pictures_to_action_s total_s evidence'.split()
    rows=sorted([read(p) for p in root.glob('*/trial.json')],key=lambda r:r['start'])
    with (root/'results.csv').open('w') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
    dump(root/'results.json',rows)
def act(a,d,c,task,t,pt,row):
    if task in ('cap','clear'):
        from flask import approach
        return approach(a,d,c,t,pt,row)
    ax=t['axis']; dz=np.array([0.,0.,1.])
    high=pt+dz*t['pre']
    if t.get('opening'):grip(a,d,'open',t['opening'])
    route=[(pt+dz*z,b) for z,b in t.get('via',[])]+[(high,ax)]
    if task=='circle':
        from precision import stage,corrected
        ff=read('feed.json')
        dump(d/'feedforward.json',ff)
        stage(a,d,high,ff)
        row['hover']=corrected(a,d,'hover',high,ff['hover'])
        r={'status':'contact' if row['hover']['contact'] else 'ok'}
    else:
        r=move(a,d,'approach',route,4.5)
    before=image(a,d,c,'pre')
    if r['status']=='contact':row.update(note='approach contact');return
    return descend(a,d,c,task,t,pt,row,before,high,ff if task=='circle' else None)

def descend(a,d,c,task,t,pt,row,before,high,ff):
    from precision import corrected
    ax=t['axis'];dz=np.array([0.,0.,1.])
    # The single final descent starts above the target. No XY adjustment after touchdown.
    goal=pt-dz*t['depth']
    if task!='hole':goal=goal+np.r_[np.array(ax[:2])*t.get('pad',0),0.]
    row.update(before=before['tip'],goal=goal)
    if task in ('hole','circle'):
        B,h=basis(a.name)
        observer=touch_height.Follow(lambda q: float(B[2]@a.fk(q)))
        rise=a.profile['torque_model']['firm_rise_Nm']
        dump(d/'before.json',before)
        with a.pressing(rise_Nm=[np.inf if u is None else u for u in rise]),a.watching(observer):
            if task=='circle':
                corrected(a,d,'lower',goal,ff['lower'])
                r=read(d/'lower.json')['receipt']
            else:
                bias=np.r_[0.5*(high[:2]-before['tip'][:2]),0.]
                row['bias']=bias
                r=move(a,d,'insert',[(pt+bias+dz*28,ax),(goal+bias,ax)],4.)
        event=None if observer.touch is None else dict(after_s=observer.touch['at_s'])
        dump(d/'result.json',dict(result=dict(motion_log=r['stream']['log'],touch=event)))
        contact_samples(a,d)
        z=read(d/'contacts.json')
        q=np.array(z['tip'] or z['minimum_tip_mm'])
        row.update(onset=z['onset_s'],contact=bool(r['stream'].get('contact')),min_z=z['minimum_tip_mm'][2],deck_delta=q[2]-pt[2],xy_mm=np.linalg.norm(q[:2]-pt[:2]))
        print('deck delta, lateral',row['deck_delta'],row['xy_mm'],flush=True)
        row.update(endpoint=q,travel=q-before['tip'],motion_error=q-goal)
        if task=='circle':
            now=pose(a)
            move(a,d,'withdraw',[(now['tip']+dz*t['retreat'],ax)],2.7)
            image(a,d,c,'after')
            return
        bottom=image(a,d,c,'down')
    current=pose(a)
    retreat=current['tip'].copy();retreat[2]=pt[2]+t['retreat']
    move(a,d,'withdraw',[(current['tip']+dz*32,ax),(retreat,t.get('out_axis',ax))],3.5)
    image(a,d,c,'after')
def trial(args):
    task,c,t=args.task,args.camera,read(args.target)
    root=args.output;d=root/args.id
    if args.at_second_view:
        req=read(d/'request.json')
        t=req['target']; row=req['row']
        task,c=row['task'],row['camera']
    fit=None
    if task in ('hole','circle'):
        from fit import positioning_fit
        fit=positioning_fit(task,t)
        print('Closed tool fit in mm',fit,flush=True)
    a=Arm('arm4')
    points=list(views(t,args.index))
    if args.dry_run:
        for p in points:print(p,preview(a,[p],t['centre'],c))
        return
    if args.at_second_view:
        row.update(pictures_start=read(d/'viewa.json')['time'], recovery='Process interrupted at second view, resumed by capture at same pose.')
    else:
        d.mkdir(parents=True)
        row=dict(id=args.id,task=task,camera=c,target=t['name'],index=args.index,start=time.time(),success=None)
        dump(d/'request.json',dict(row=row,target=t,views=points,fit=fit))
    try:
        if args.at_second_view:
            image(a,d,c,'b',2)
        else:
            if task in ('hole','circle') and a.gripper()>.01:grip(a,d,'empty',0)
            if task in ('cap','clear'):grip(a,d,'open',t['opening'])
            for name,p in zip(('a','b'),points):
                move(a,d,'view'+name,[p],4 if name=='a' else 3)
                if name=='a':row['pictures_start']=time.time()
                image(a,d,c,name,2)
        cv2.imwrite(str(d/'pair.jpg'),np.hstack([cv2.imread(str(exposure(d/name,c))) for name in ('a','b')]))
        marks=waitfile(d/'pick.json')
        pt=localize(d,c,task,marks)
        loc=read(d/'localization.json')
        row.update({k:loc[k] for k in ('gap','method','point','fraction')})
        print('Patch NCC',loc['ncc'],'planned tip height mm',round(pt[2]-t['depth'],2),flush=True)
        if args.review:waitfile(d/'proceed.json')
        row['pictures_to_action_s']=time.time()-row['pictures_start']
        act(a,d,c,task,t,pt,row)
    except BaseException as e:
        row.update(error=str(e)[:400]);raise
    finally:
        row.update(total_s=time.time()-row['start'])
        picture_sheet(d,c)
        row['evidence']=str(d.relative_to(root)/'review.jpg')
        row['pictures']=[str(p.relative_to(root)) for p in sorted(d.glob('*/*.png'))]
        record(root,row)
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('task',choices=['circle','hole','cap','clear']);ap.add_argument('camera',choices=['M','D'])
    ap.add_argument('target',type=Path);ap.add_argument('id');ap.add_argument('index',type=int)
    ap.add_argument('--dry-run',action='store_true');ap.add_argument('--review',action='store_true')
    ap.add_argument('--at-second-view',action='store_true',help='Resume at a verified stationary second hover before exposure')
    ap.add_argument('--output',type=Path,default=Path('run'))
    trial(ap.parse_args())

def finish_circle(d):
    """Rebuild the one trial record from existing receipts after an interrupted final frame. No motion."""
    a=Arm('arm4')
    row=read(d/'request.json')['row'];c=row['camera']
    loc=read(d/'localization.json')
    row.update({k:loc[k] for k in ('gap','method','point','fraction')})
    row.update(pictures_start=read(d/'viewa.json')['time'],hover=read(d/'hover_eval.json'),before=read(d/'before.json')['tip'],goal=read(d/'lower_eval.json')['goal'])
    row['pictures_to_action_s']=read(d/'stage-intent.json')['time']-row['pictures_start']
    z=read(d/'contacts.json');q=np.array(z['tip'] or z['minimum_tip_mm']);pt=np.array(row['point'])
    row.update(onset=z['onset_s'],contact=bool(read(d/'lower_eval.json')['contact']),min_z=z['minimum_tip_mm'][2],deck_delta=q[2]-pt[2],xy_mm=np.linalg.norm(q[:2]-pt[:2]),endpoint=q,travel=q-row['before'],motion_error=q-row['goal'])
    dump(d/'after_original_pose.json',read(d/'after/pose.json'))
    image(a,d,c,'after')
    row.update(total_s=time.time()-row['start'],recovery='Process exited 143 during post frame. Captured at untouched retreat. Times from receipts incl. interruption.')
    picture_sheet(d,c)
    row['evidence']=str(d.name+'/review.jpg')
    row['pictures']=[str(p.relative_to(d.parent)) for p in sorted(d.glob('*/*.png'))]
    record(d.parent,row)

def resume_hover(d,log):
    """Complete a circle whose native log has only baseline and holding, before the first trajectory sample."""
    a=Arm('arm4')
    req=read(d/'request.json');row=req['row'];c=row['camera'];t=req['target']
    loc=read(d/'localization.json')
    row.update({k:loc[k] for k in ('gap','method','point','fraction')})
    row.update(pictures_start=read(d/'viewa.json')['time'],hover=read(d/'hover_eval.json'),
               recovery='Process terminated during baseline and holding only. No step. Resumed at measured hover.',setup_log=str(log))
    row['pictures_to_action_s']=read(d/'stage-intent.json')['time']-row['pictures_start']
    (d/'lower-intent.json').rename(d/'interrupted-setup.json')
    (d/'before.json').rename(d/'first-hover.json')
    before=image(a,d,c,'pre_resume')
    pt=np.array(row['point'])
    descend(a,d,c,'circle',t,pt,row,before,row['hover']['goal'],read(d/'feedforward.json'))
    row.update(total_s=time.time()-row['start'])
    picture_sheet(d,c)
    row['evidence']=str(d.name+'/review.jpg')
    row['pictures']=[str(p.relative_to(d.parent)) for p in sorted(d.glob('*/*.png'))]
    record(d.parent,row)
