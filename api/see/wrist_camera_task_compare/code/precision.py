"""Verify feedback positioning in free air. Uses Arm.move_to, tic.tip_of and bench-camera-accuracy poses.
Unlike the multi-waypoint hover native_cartesian_path_capture, measure the settled position too.
"""
from survey import Arm,basis,pose,path,Path,np,dump,read,preview
from study import at
import time,sys,json
DOWN=[0.,0.,-1.]
def feedback(a,out,point,axis=DOWN,passes=5,solver='position_axis',settle=1.6):
    goal,kw=path(a,[(point,axis)])
    before=pose(a)
    dump(out.with_suffix('.intent.json'),dict(before=before,wanted_tip=point,flange_m=goal[0],axis=axis))
    r=a.move_to(goal[0],tool_axis=kw['tool_axes'][0],solver=solver,passes=passes)
    initial=pose(a)
    time.sleep(settle)
    p=pose(a)
    time.sleep(.45)
    q=pose(a)
    delta=q['tip']-point
    item=dict(before=before,immediate=initial,settled=q,goal=point,goal_flange_m=goal[0],result=r,
              drift_mm=q['tip']-p['tip'],flange_error_mm=1000*basis(a.name)[0]@(a.ee()-goal[0]),
              tip_error_mm=delta,tip_residual_mm=np.linalg.norm(delta),xy_mm=np.linalg.norm(delta[:2]))
    dump(out,item)
    print(out.name,'passes',[round(s['residual_mm'],1) for s in r['passes']],'flange',item['flange_error_mm'].round(2),'tip delta',delta.round(2),'tip norm',round(np.linalg.norm(delta),2),'drift',item['drift_mm'].round(2),'axis',q['axis'].round(3),flush=True)
    return item
def drill(a,d,point,travel,solver,passes):
    d.mkdir(parents=True)
    before=feedback(a,d/'hover.json',point,solver=solver,passes=passes)
    at(a,d/'hover',['d405'],1)
    if before['result'].get('contacts'):return
    goal=np.array(point)-[0.,0.,travel]
    after=feedback(a,d/'lower.json',goal,solver=solver,passes=1)
    at(a,d/'lower',['d405'],1)
    actual=after['settled']['tip']-before['settled']['tip']
    dump(d/'drill.json',dict(command_mm=[0,0,-travel],achieved_mm=actual,xy_drift_mm=np.linalg.norm(actual[:2]),error_mm=after['tip_error_mm']))
    print('actual travel',actual.round(2))
def compensate(ref):
    """Measure the settled bias of point-tool-down, including fingertip deflection. No retreat or empty-jaw relief."""
    ff=read(ref/'feedforward.json') if (ref/'feedforward.json').exists() else {}
    for k in ['hover','lower']:
        if k not in ff:
            r=read(ref/(k+'.json'))
            ff[k]=dict(xyz=-np.array(r['tip_error_mm']),slope=np.array(DOWN)-r['settled']['axis'])
        else:
            r=read(ref/(k+'_eval.json'))
            ff[k]['xyz']=np.subtract(ff[k]['xyz'],r['tip_error'])
            ff[k]['slope']=np.subtract(ff[k]['slope'],np.subtract(r['axis'],DOWN))
    return ff
def corrected(a,d,key,point,ff):
    from trial import move
    x=np.array(point)+ff['xyz'];axis=np.array(DOWN)+ff['slope']
    if key=='hover':
        r=feedback(a,d/'hover.json',x,axis=axis,passes=1)
        q=r['settled'];drift=r['drift_mm'];contact=r['result'].get('contacts')
    else:
        r=move(a,d,'lower',[(x,axis)],2.4)
        time.sleep(1.6);p=pose(a);time.sleep(.45);q=pose(a)
        drift=q['tip']-p['tip'];contact=r['stream'].get('contact')
    actual=q['tip']-point
    ideal=path(a,[(point,DOWN)])[0][0]
    stats=dict(goal=point,tip=q['tip'],axis=q['axis'],flange_mm=1000*basis(a.name)[0]@(a.ee()-ideal),tip_error=actual,norm_mm=np.linalg.norm(actual),xy_mm=np.linalg.norm(actual[:2]),drift=drift,contact=contact)
    dump(d/(key+'_eval.json'),stats)
    print(key,'w.r.t. task',stats,flush=True)
    return stats
def verify(a,d,point,travel,ff):
    from trial import move
    d.mkdir(parents=True)
    dump(d/'feedforward.json',ff)
    if 'stage' in ff: stage(a,d,point,ff)
    b=corrected(a,d,'hover',point,ff['hover'])
    at(a,d/'hover',['d405'],1)
    end=corrected(a,d,'lower',np.asarray(point)-[0,0,travel],ff['lower'])
    at(a,d/'lower',['d405'],1)
    actual=end['tip']-b['tip']
    dump(d/'drill.json',dict(command_mm=[0,0,-travel],achieved_mm=actual,xy_drift_mm=np.linalg.norm(actual[:2]),error_mm=end['tip_error']))
    print('actual travel',actual.round(2))
def stage(a,d,p,ff):
    from trial import move
    return move(a,d,"stage",[(np.array(p)+ff["stage"]["xyz"],ff["stage"]["axis"])],3.5)
if __name__=='__main__':
    a=Arm('arm4');p=json.loads(sys.argv[2]);travel=float(sys.argv[3])
    if '--dry-run' in sys.argv:
        for x in (p,np.array(p)-[0,0,travel]):print(preview(a,[(x,DOWN)],x,'D'))
    elif sys.argv[4]=='fixed':verify(a,Path(sys.argv[1]),p,travel,read(sys.argv[5]))
    elif sys.argv[4]=='verify':verify(a,Path(sys.argv[1]),p,travel,compensate(Path(sys.argv[5])))
    else:drill(a,Path(sys.argv[1]),p,travel,sys.argv[4],int(sys.argv[5]))
