"""Estimate post-hoc hole misses in mm at independently measured rim contact height. No dispatch."""
from trial import getcam,Path,read,ray,plane,np,proj
import sys
def missed(d):
    r=read(d/'trial.json')
    c=read(d/'contacts.json')
    tip=np.array(c['tip'] or c['minimum_tip_mm'])
    centres=[plane(ray(getcam(d/name,r['camera']),uv),tip[2]) for name,uv in zip(('a','b'),read(d/'localization.json')['uv'])]
    centre=np.mean(centres,axis=0)
    return dict(tip=tip,centres=centres,offset=np.linalg.norm(tip[:2]-centre[:2]),pre=proj(getcam(d/'pre',r['camera']),centre))
if __name__=='__main__' and sys.argv[1] not in ('circle','register','transfer','size','grasp','compare','height'):
    for k in sys.argv[1:]:
        print(k,{n:np.round(v,1).tolist() for n,v in missed(Path('run')/k).items()})

def judge_circle(d,mark,arrival,comment):
    """Back-project the mark on the post-withdrawal frame, show the earlier tip there, and score."""
    from trial import exposure,write_csv,cv2,dump
    r=read(d/'trial.json');c=r['camera']
    cam=getcam(d/'after',c)
    request=read(d/'request.json')
    t=request['target']
    # The first series predates saved tool sections. Preserve its declared scoring geometry.
    fit=request.get('fit') or dict(diameter_mm=23.58,radial_margin_mm=5.)
    margin=round(fit['radial_margin_mm'],1)
    # The survey table origin is a fixed scoring plane independent of the stereo height.
    ref=plane(ray(cam,mark),0.)
    endpoint=np.array(r['endpoint'])
    landing=endpoint.copy();landing[2]=ref[2]
    delta=landing-ref
    err=np.linalg.norm(delta[:2])
    pix=proj(cam,landing)
    im=cv2.imread(str(exposure(d/'after',c)))
    for origin,radius,col in [(ref,t['radius'],(0,180,0)),(ref,margin,(0,220,255)),(landing,fit['diameter_mm']/2,(200,40,220))]:
        pts=[proj(cam,origin+radius*np.array([np.cos(v),np.sin(v),0])) for v in np.linspace(0,2*np.pi,120)]
        cv2.polylines(im,[np.rint(pts).astype(np.int32)],True,col,2,cv2.LINE_AA)
    cv2.drawMarker(im,tuple(np.rint(pix).astype(int)),(0,0,255),cv2.MARKER_CROSS,13,2)
    cv2.imwrite(str(d/'scored.jpg'),im)
    r.update(reference=ref,post_pixel=mark,landing_mm=err,cam_error=np.subtract(r['point'],ref),arrival=bool(arrival),margin_mm=margin,success=int(bool(arrival) and err<=margin),note=comment)
    print('post',ref.round(2),'tip',endpoint.round(2),'offset',round(err,2),'success',r['success'])
    dump(d/'trial.json',r);write_csv(d.parent)
if __name__=='__main__' and sys.argv[1]=='circle':
    judge_circle(Path('run')/sys.argv[2],list(map(float,sys.argv[3:5])),int(sys.argv[5]),sys.argv[6])

def recover_mark(src,uv,anchors,other):
    """Register an image-defined circle via manually matched surrounding flecks after centre loss."""
    import cv2
    A=np.c_[anchors,np.ones(len(anchors))]
    M=np.linalg.lstsq(A,other,rcond=None)[0]
    return dict(source=src,source_uv=uv,anchors=anchors,now=other,uv=np.r_[uv,1]@M,rms=np.sqrt(np.mean(np.sum((A@M-other)**2,axis=1))))
if __name__=='__main__' and sys.argv[1]=='register':
    from trial import dump
    import json
    data=recover_mark(*json.loads(sys.argv[4]))
    dump(Path('run')/sys.argv[2]/(sys.argv[3]+'-anchors.json'),data)
    print(data['uv'],data['rms'])

def transfer(d,phase,src,src_phase,anchor_pixels,uv):
    """Project approximate neighbour positions between two views, register each, fit planar mark locally."""
    from trial import cv2,exposure,rgb,dump
    from study import rack
    cam=read(d/'request.json')['row']['camera']
    a=getcam(src/src_phase,cam);b=getcam(d/phase,cam)
    im1=rgb(exposure(src/src_phase,cam));im2=rgb(exposure(d/phase,cam))
    tgt=[];matches=[]
    out=cv2.cvtColor(im2,cv2.COLOR_RGB2BGR)
    for i,p in enumerate(anchor_pixels):
        q=proj(b,plane(ray(a,p),0.))
        hit=rack.follow(im1,p,im2,q,patch_px=6,search_px=14)
        matches.append(hit)
        tgt.append(hit['uv'])
        x,y=np.rint(hit['uv']).astype(int)
        cv2.circle(out,(x,y),6,(0,220,255),1)
        cv2.putText(out,str(i),(x+6,y-6),0,.34,(0,220,255))
    r=recover_mark(str(src/src_phase),uv,anchor_pixels,tgt)
    r['matches']=matches
    cv2.drawMarker(out,tuple(np.rint(r['uv']).astype(int)),(60,0,255),cv2.MARKER_CROSS,12,1)
    cv2.imwrite(str(d/(phase+'-witness.jpg')),out)
    dump(d/(phase+'-anchors.json'),r)
    print(phase,r['uv'].round(1),round(r['rms'],1),[m['score'] for m in matches])
if __name__=='__main__' and sys.argv[1]=='transfer':
    import json
    for phase in sys.argv[3].split(','):
        transfer(Path('run')/sys.argv[2],phase,Path('run')/sys.argv[4],sys.argv[5],*json.loads(sys.argv[6]))

def setup_size(folder,cam,pairs):
    """Review-only geometry. Estimate apparent surface heights for the later independent wrist-view audit."""
    from trial import dump,exposure
    from study import vision
    results=[]
    for p,q in pairs:
        ca=getcam(folder/'a',cam);cb=getcam(folder/'b',cam)
        from trial import tic
        x,g=tic.meet([ray(ca,p),ray(cb,q)])
        estimates=[]
        if cam=='D':
            for name,px,c in [('a',p,ca),('b',q,cb)]:
                depth=np.load(folder/name/'d4050.npy')
                u,v=px
                region=depth[v-3:v+4,u-3:u+4]
                vals=region[vision.valid_depth(region)]
                o,r=ray(c,px)
                if vals.size:estimates.append(o+r*1000*np.median(vals)/(r@c[0][:3,2]))
        print(p,q,x.round(1),round(g,1),np.array(estimates).round(1))
        results.append(dict(marks=[p,q],stereo=x,gap=g,depth=estimates))
    dump(folder/('survey_'+cam+'.json'),results)
if __name__=='__main__' and sys.argv[1]=='size':
    import json
    setup_size(Path(sys.argv[2]),sys.argv[3],json.loads(sys.argv[4]))

def judge_grasp(d,uv,height,ok,note,view='pre'):
    """Score without using any observation for motion. Compare to the assigned near image at review height."""
    from trial import dump,write_csv,cv2,exposure
    r=read(d/'trial.json');c=r['camera']
    cam=getcam(d/view,c)
    ref=plane(ray(cam,uv),height)
    q=np.array(r['endpoint'])
    projected=proj(cam,np.r_[q[:2],height])
    im=cv2.imread(str(exposure(d/view,c)))
    cv2.drawMarker(im,tuple(np.rint(projected).astype(int)),(10,10,255),cv2.MARKER_CROSS,23,2)
    cv2.circle(im,tuple(uv),8,(80,245,0),2)
    cv2.imwrite(str(d/'scored.jpg'),im)
    r.update(reference=ref,reference_pixel=uv,reference_view=view,landing_mm=np.linalg.norm(q[:2]-ref[:2]),cam_error=np.subtract(r['point'],ref),success=int(ok),note=note)
    dump(d/'trial.json',r);write_csv(d.parent)
    print(d,ref.round(1),r['cam_error'].round(1),round(r['landing_mm'],1),ok)
if __name__=='__main__' and sys.argv[1]=='grasp':
    judge_grasp(Path('run')/sys.argv[2],list(map(int,sys.argv[3:5])),float(sys.argv[5]),int(sys.argv[6]),sys.argv[7],*sys.argv[8:])
if __name__=='__main__' and sys.argv[1]=='compare':
    from trial import tic
    import json
    a,b=[getcam(Path('run')/p,'D') for p in sys.argv[2:4]]
    for p,q in json.loads(sys.argv[4]):
        x,g=tic.meet([ray(a,p),ray(b,q)])
        print(p,q,x.round(2),round(g,2))
def patch_height(d,p):
    from trial import depth,vision
    cam=getcam(d,'D')
    u,v=p
    raw=np.load(d/'d4050.npy')[v-3:v+4,u-3:u+4]
    good=vision.valid_depth(raw)
    if good.any():
        o,r=ray(cam,p)
        print(p,round(good.mean(),2),(o+r*1000*np.median(raw[good])/(r@cam[0][:3,2])).round(1))
if __name__=='__main__' and sys.argv[1]=='height':
    import json
    for p in json.loads(sys.argv[3]):patch_height(Path('run')/sys.argv[2],p)
