"""Compare the marked cap or clear walls in the assigned camera only.
Unlike align-grasp-direction and inspect-grasp-alignment we have no common depth view.
No screw turning like reviewed-cap-turn or turn-in-place. Use the assigned wrist to
compute a roll directly in the table plane for one approach. Extends review-grasp-contact and flask-level-grasp with the trial runner's
one wrist, slide release, single downward stroke and return to measured start.
"""
from trial import *
from survey import oriented,HERE
from precision import corrected
import sys,hashlib,slide
sys.path.insert(0,str(HERE.parents[1]/'grasp/review-grasp-contact/scripts'))
from contact_review import evaluate_contact_review

def alignment(d,c,p,uv):
    """Use a second landmark along the object's length in the first assigned wrist image."""
    q=plane(ray(getcam(d/'a',c),uv),p[2])
    j=norm(np.cross(q-p,[0,0,1]))
    if j[0]>0:j=-j
    return j

def turn(a,d,key,p,axis,jaw,seconds=4.0):
    goals,kw=oriented(a,p,axis,jaw)
    dump(d/(key+'-intent.json'),dict(point=p,axis=axis,jaw=jaw,start=pose(a),time=time.time()))
    r=a.move_path(goals,duration_s=seconds,**kw)
    state=pose(a)
    dump(d/(key+'.json'),dict(receipt=r,end=state,time=time.time()))
    print(key,r['status'],state['tip'].round(1),closing(a,state['T']).round(2),flush=True)
    return r

def contact_review(d,c,v):
    f=exposure(d/'down',c)
    ok=v['close']
    evidence=dict(image_path=str(f),image_sha256=hashlib.sha256(f.read_bytes()).hexdigest(),
        frame_s=read(f.with_suffix('.json'))['stamp'],target_in_gap=ok,opposing_sides=ok,
        target_moved=v.get('moved',False),bounded_trial_justified=ok,
        fingers={k:dict(placement='beside_target' if ok else 'unknown',evidence=v[k]) for k in ['left','right']},
        depth_limitations='Single oblique photograph, no tactile proof. See pre and down for apparent wall overlap.')
    dump(d/'finger_review.json',dict(review=evidence,assessment=evaluate_contact_review(evidence,now_s=time.time())))

def stage_jaw(a,d,high,ff,jaw):
    st=ff['stage']
    return turn(a,d,'stage',high+st['xyz'],st['axis'],jaw)


def approach(a,d,c,t,pt,row):
    """After paired wrist marks, align the empty jaw and make the single straight approach."""
    z=np.array([0.,0.,1.])
    prev=read(d/'b/pose.json')
    oldjaw=closing(a,np.array(prev['T']))
    marks=read(d/'pick.json')
    jaw=alignment(d,c,pt,marks[2])
    row.update(jaw=jaw)
    ff=read(t['feed'])
    dump(d/'feedforward.json',ff)
    high=pt+z*t['pre']
    goal=pt-z*t['depth']
    stage_jaw(a,d,high,ff,jaw)
    h=corrected(a,d,'hover',high,ff['hover'])
    row.update(hover=h,goal=goal)
    return from_hover(a,d,c,t,pt,row)

def from_hover(a,d,c,t,pt,row):
    z=np.array([0.,0.,1.])
    prev=read(d/'b/pose.json')
    oldjaw=closing(a,np.array(prev['T']))
    goal=pt-z*t['depth']
    ff=read(d/'feedforward.json')
    before=image(a,d,c,'pre')
    row.update(before=before['tip'])
    if (d/'inspect_pre').exists():
        verdict=waitfile(d/'hover_review.json')
        if not verdict['descend']:
            row.update(success=0,note=verdict['note'],endpoint=before['tip'],travel=[0,0,0],motion_error=np.array(before['tip'])-goal,xy_mm=np.linalg.norm((before['tip']-goal)[:2]))
            move(a,d,'withdraw',[(before['tip']+z*45,before['axis'])],3.)
            turn(a,d,'return_view',np.array(prev['tip']),prev['axis'],oldjaw)
            image(a,d,c,'after')
            return
    corrected(a,d,'lower',goal,ff['lower'])
    time.sleep(.5)
    down=image(a,d,c,'down')
    actual=np.array(down['tip'])
    row.update(endpoint=actual,travel=actual-before['tip'],motion_error=actual-goal,xy_mm=np.linalg.norm((actual-goal)[:2]),
               actual_jaw=closing(a,np.array(down['T'])))
    slide.watch_preview(d)
    picture_sheet(d,c)
    v=waitfile(d/'review.json')
    contact_review(d,c,v)
    if v['close']:
        grasp_once(a,d,c,t,row)
    else:row.update(success=0,note=v['note'])
    now=pose(a)
    move(a,d,'withdraw',[(now['tip']+z*t['retreat'],now['axis'])],3.0)
    turn(a,d,'return_view',np.array(prev['tip']),prev['axis'],oldjaw)
    image(a,d,c,'after')

def grasp_once(a,d,c,t,row):
    z=np.array([0.,0.,1.])
    outcome=slide.close(a,d,read(d/'review.json'),t['opening'],t['close_to'])
    row.update(slide_release=outcome['released'],width_mm=outcome.get('jaw_width_mm'))
    if outcome['released']:
        row.update(success=0,note='Slide alarm. Opened immediately without lifting.')
        return
    low=image(a,d,c,'closed')
    row['closed']=low['tip']
    picture_sheet(d,c)
    decision=waitfile(d/'lift_review.json')
    if decision['lift']:
        start=np.array(low['tip'])
        axis=low['axis']
        move(a,d,'raise',[(start+30*z,axis)],2.6)
        up=image(a,d,c,'lift')
        row.update(lift_mm=up['tip'][2]-start[2],lift_width=up['grip']*a.profile['gripper']['max_opening_m']*1000)
        # Supported return along the commanded reverse stroke. Record height before release.
        return_goal=start-np.r_[np.subtract(up['tip'],start)[:2],0.]
        row['return_command']=return_goal
        move(a,d,'replace',[(return_goal,axis)],2.8)
        back=image(a,d,c,'back')
        row.update(return_error=np.array(back['tip'])-start,back_width=back['grip']*a.profile['gripper']['max_opening_m']*1000)
    else:row.update(success=0,note=decision['note'])
    grip(a,d,'release',t['opening'])

def survey_views(a,d,t,idx,run):
    """Plan or take setup views. These are outside trial scoring and never supply a trial point."""
    for i,(phase,p) in enumerate(zip(['a','b'],views(t,idx))):
        if run:
            d.mkdir(parents=True,exist_ok=True)
            move(a,d,'setup'+phase,[p],6. if i==0 else 3.)
            time.sleep(1.6)
            at(a,d/phase,['module2','d405'],1)
        else:
            result=preview(a,[p],t['centre'],'M')
            print(idx,phase,result.get('uv','invalid'),flush=True)

if __name__=='__main__':
    a=Arm('arm4')
    if sys.argv[1]=='plan':
        for i in range(10):survey_views(a,None,read(sys.argv[2]),i,False)
    if sys.argv[1]=='setup':
        survey_views(a,Path(sys.argv[3]),read(sys.argv[2]),int(sys.argv[4]),True)

def in_air(a,d,point,jaw,ff,travel):
    """Rehearse the grasp stroke with tips in air, estimate local feedback error, then undo the roll."""
    initial=pose(a)
    d.mkdir(parents=True)
    dump(d/'feedforward.json',ff)
    stage_jaw(a,d,point,ff,jaw)
    before=corrected(a,d,'hover',point,ff['hover'])
    at(a,d/'hover',['d405'],1)
    after=corrected(a,d,'lower',point-[0.,0.,travel],ff['lower'])
    at(a,d/'lower',['d405'],1)
    dump(d/'drill.json',dict(command_mm=[0,0,-travel],achieved_mm=after['tip']-before['tip'],error_mm=after['tip_error']))
    turn(a,d,'undo',initial['tip'],initial['axis'],closing(a,initial['T']))
if __name__=='__main__' and sys.argv[1]=='air':
    in_air(a,Path(sys.argv[2]),np.array(json.loads(sys.argv[3])),np.array(json.loads(sys.argv[4])),read(sys.argv[5]),float(sys.argv[6]))

def continue_at_hover(a,d):
    """Use the existing stationary endpoint after a session interruption during the approach. No hover replay."""
    req=read(d/'request.json');row=req['row'];c=row['camera'];t=req['target']
    loc=read(d/'localization.json')
    row.update({k:loc[k] for k in ('gap','method','point','fraction')})
    pt=np.array(row['point']);high=pt+[0,0,t['pre']]
    p=pose(a);time.sleep(.5);q=pose(a)
    flange=1000*basis(a.name)[0]@(a.ee()-path(a,[(high,[0,0,-1])])[0][0])
    hover=dict(goal=high,tip=q['tip'],axis=q['axis'],flange_mm=flange,tip_error=q['tip']-high,drift=q['tip']-p['tip'])
    dump(d/'hover_eval.json',hover)
    row.update(pictures_start=read(d/'viewa.json')['time'],hover=hover,goal=pt-[0,0,t['depth']],jaw=read(d/'stage-intent.json')['jaw'],recovery='Interrupted during hover. Measured stationary endpoint and continued from there before first descent.')
    row['pictures_to_action_s']=read(d/'stage-intent.json')['time']-row['pictures_start']
    from_hover(a,d,c,t,pt,row)
    row.update(total_s=time.time()-row['start'])
    picture_sheet(d,c)
    row['evidence']=str(d.name+'/review.jpg')
    row['pictures']=[str(p.relative_to(d.parent)) for p in sorted(d.glob('*/*.png'))]
    record(d.parent,row)
if __name__=='__main__' and sys.argv[1]=='resume-hover':
    continue_at_hover(a,Path(sys.argv[2]))

def recovery_view(a,d,points,seconds,opening=None):
    """Observe a displaced flask outside a trial. Reuse native Cartesian path and record the final wrist view."""
    d.mkdir(parents=True)
    if opening is not None:grip(a,d,'aperture',opening)
    move(a,d,'recovery',points,seconds)
    image(a,d,'D','after')
if __name__=='__main__' and sys.argv[1]=='recovery':
    recovery_view(a,Path(sys.argv[2]),json.loads(sys.argv[3]),float(sys.argv[4]),None if len(sys.argv)<6 else float(sys.argv[5]))

def restore(a,d,phase,params):
    """Recovery outside the comparison. Reuse turn, the visual release monitor, wrist evidence and grip feedback."""
    z=np.array([0.,0.,1.])
    if phase=='orient':
        d.mkdir(parents=True)
        grip(a,d,'open',params['opening'])
        dump(d/'restore.json',params)
        turn(a,d,'orient',params['hover'],params['axis'],params['jaw'],7.)
        image(a,d,'D','pre')
    if phase=='lower':
        move(a,d,'descend',[(params['point'],params['axis'])],3.2)
        time.sleep(1.5)
        image(a,d,'D','down')
        slide.watch_preview(d)
    if phase=='close':
        outcome=slide.close(a,d,params,read(d/'restore.json')['opening'],params['target'])
        image(a,d,'D','closed')
    if phase=='raise':
        p=pose(a)
        move(a,d,'raise',[(p['tip']+params['height']*z,p['axis'])],2.8)
        image(a,d,'D','lift')
    if phase=='orient_payload':
        turn(a,d,params.get('step','orient_payload'),params['point'],params['axis'],params['jaw'],6.)
        image(a,d,'D',params.get('step','placed_above'))
    if phase=='set':
        move(a,d,'set',[(params['point'],params['axis'])],3.)
        image(a,d,'D','back')
    if phase=='release':
        grip(a,d,'release',read(d/'restore.json')['opening'])
        p=pose(a)
        move(a,d,'withdraw',[(p['tip']+z*params['height'],p['axis'])],3.)
        image(a,d,'D','after')
if __name__=='__main__' and sys.argv[1]=='restore':
    restore(a,Path(sys.argv[2]),sys.argv[3],json.loads(sys.argv[4]))

def unseat(a,d,step,delta,opening=None):
    """Keep measured wrist orientation during a recovery set-down or withdrawal, with optional partial release."""
    p=pose(a)
    if opening is not None:grip(a,d,step+'_open',opening)
    goal=a.ee()+basis(a.name)[0].T@np.array(delta)/1000.
    if np.linalg.norm(delta):
        r=a.move_path([goal],preserve_rotation=True,duration_s=2.5)
        dump(d/(step+'_motion.json'),dict(start=p,result=r,delta=delta))
        print(r['status'])
    time.sleep(1.2)
    image(a,d,'D',step)
if __name__=='__main__' and sys.argv[1]=='release-step':
    unseat(a,Path(sys.argv[2]),sys.argv[3],json.loads(sys.argv[4]),None if len(sys.argv)<6 else float(sys.argv[5]))
def finish_withdrawn(a,d):
    """Finish interrupted bookkeeping from saved wrist and arm feedback. Only observe."""
    req=read(d/'request.json');row=req['row'];c=row['camera'];t=req['target']
    loc=read(d/'localization.json')
    row.update({k:loc[k] for k in ('gap','method','point','fraction')})
    pt=np.array(row['point']);goal=pt-[0,0,t['depth']]
    before=read(d/'pre/pose.json');q=read(d/'down/pose.json');actual=np.array(q['tip'])
    row.update(pictures_start=read(d/'viewa.json')['time'],hover=read(d/'hover_eval.json'),goal=goal,jaw=read(d/'stage-intent.json')['jaw'],recovery='Process exited after withdrawal. Recorded stationary after view.')
    row.update(before=before['tip'],endpoint=actual,travel=actual-before['tip'],motion_error=actual-goal,xy_mm=np.linalg.norm((actual-goal)[:2]),actual_jaw=closing(a,np.array(q['T'])))
    row['pictures_to_action_s']=read(d/'stage-intent.json')['time']-row['pictures_start']
    if (d/'close.json').exists():
        out=read(d/'close.json')
        row.update(slide_release=out['released'],width_mm=out.get('jaw_width_mm'))
    if (d/'back/pose.json').exists():
        lo,up,back=[read(d/name/'pose.json') for name in ('closed','lift','back')]
        span=a.profile['gripper']['max_opening_m']*1000
        row.update(closed=lo['tip'],lift_mm=up['tip'][2]-lo['tip'][2],lift_width=up['grip']*span,
                   back_width=back['grip']*span,return_error=np.subtract(back['tip'],lo['tip']),
                   return_command=read(d/'replace-intent.json')['points'][0][0])
    image(a,d,c,'after')
    row.update(total_s=time.time()-row['start'])
    picture_sheet(d,c)
    row['evidence']=str(d.name+'/review.jpg')
    row['pictures']=[str(p.relative_to(d.parent)) for p in sorted(d.glob('*/*.png'))]
    record(d.parent,row)
if __name__=='__main__' and sys.argv[1]=='finish':
    finish_withdrawn(a,Path(sys.argv[2]))

def finish_hover_miss(a,d):
    """After confirmed empty withdrawal, restore the viewing orientation and save an interrupted hover miss."""
    req=read(d/'request.json');row=req['row'];c=row['camera'];t=req['target']
    loc=read(d/'localization.json')
    row.update({k:loc[k] for k in ('gap','method','point','fraction')})
    q=np.array(read(d/'pre/pose.json')['tip']); goal=np.array(row['point'])-[0,0,t['depth']]
    row.update(pictures_start=read(d/'viewa.json')['time'],hover=read(d/'hover_eval.json'),goal=goal,jaw=read(d/'stage-intent.json')['jaw'],recovery='Interrupted at hover and after withdrawal. Restored view from empty stationary hover.')
    row.update(before=q,endpoint=q,travel=[0,0,0],motion_error=q-goal,success=0,note=read(d/'hover_review.json')['note'])
    row['pictures_to_action_s']=read(d/'stage-intent.json')['time']-row['pictures_start']
    prev=read(d/'b/pose.json')
    turn(a,d,'restore_view',np.array(prev['tip']),prev['axis'],closing(a,np.array(prev['T'])))
    image(a,d,c,'after')
    row.update(total_s=time.time()-row['start'])
    picture_sheet(d,c)
    row['evidence']=str(d.name+'/review.jpg')
    row['pictures']=[str(p.relative_to(d.parent)) for p in sorted(d.glob('*/*.png'))]
    record(d.parent,row)
if __name__=='__main__' and sys.argv[1]=='finish-miss':
    finish_hover_miss(a,Path(sys.argv[2]))

def finish_open(a,d):
    """Only the empty withdrawal after an interrupted but confirmed release. No second grip."""
    p=pose(a);t=read(d/'request.json')['target'];prev=read(d/'b/pose.json')
    dump(d/'open_feedback.json',p)
    move(a,d,'withdraw',[(p['tip']+[0,0,t['retreat']],p['axis'])],3.)
    turn(a,d,'return_view',prev['tip'],prev['axis'],closing(a,np.array(prev['T'])))
    finish_withdrawn(a,d)
    r=read(d/'trial.json')
    r['recovery']='Interrupted during release settling. Open measured before empty withdrawal.'
    dump(d/'trial.json',r);write_csv(d.parent)
if __name__=='__main__' and sys.argv[1]=='finish-open':
    finish_open(a,Path(sys.argv[2]))
