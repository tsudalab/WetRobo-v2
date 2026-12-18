"""Offline. Extend bench-camera-accuracy's point scorer to matched D405 publications and stereo_depth.point_xyz."""
from paired import read, dump, np, cv2, register, rgb, Path, sys, point_xyz, camera, proj, ray, plane
def map_pixel(meta,uv):
    k=meta['colour_intrinsics']
    return np.array([(u-k['c'+c])*meta['f'+c]/k['f'+c]+meta['c'+c] for u,c in zip(uv,'xy')])
def measure(meta,z,uv,fs):
    k=meta if fs else meta['intr']
    u,v=uv
    x,y=np.rint(uv).astype(int)
    patch=z[y-3:y+4,x-3:x+4]
    mask=(patch>0)&np.isfinite(patch)
    p=point_xyz(dict(k,depth=np.where(np.isfinite(z),z,0)),u,v)
    return None if p is None else np.array(p)*1000,float(mask.mean())
def sample(run,d,seed,i):
    fit=read(run/'handeye.json')
    m=read(d/f'd405{i}.json')
    T=np.array(m['pose']['T'])@fit['T']
    uv,corr=register(rgb(d/'d4050.jpg'),rgb(d/f'd405{i}.jpg'),seed)
    uv2=map_pixel(m,uv)
    item=dict(time=m['stamp'],seconds=m['seconds'],uv=uv,uv_left=uv2,ncc=corr,origin=T[:3,3],B=m['pose']['B'])
    for key,pix in [('native',uv),('fs',uv2),('literal',uv)]:
        z=np.load(d/f'{"d405" if key=="native" else "fs"}{i}.npy')
        xyz,valid=measure(m,z,pix,key!='native')
        pt=None if xyz is None else T[:3,:3]@xyz+T[:3,3]
        item[key]=dict(camera_mm=xyz,level_mm=pt,coverage=valid)
    return item
if __name__=='__main__' and sys.argv[1]=='check':
    import json
    for n,marks in json.loads(sys.argv[2]).items():
        for p in marks:
            q=sample(Path('run'),Path('run')/n/'burst',p,0)
            print(n,p,*[np.round(q[k]['level_mm'],1) if q[k]['level_mm'] is not None else '-' for k in ['native','fs','literal']])

def score(samples,truth,method):
    pts=[s[method]['level_mm'] for s in samples if s[method]['level_mm'] is not None]
    r=dict(method=method,n=len(pts),coverage=np.mean([s[method]['coverage'] for s in samples]))
    if not pts: return r
    x=np.array(pts)
    e=x-truth
    for s in samples:
        pt=s[method]['level_mm']
        if pt is not None:
            s[method].update(error_level=pt-truth,error_robot=np.asarray(s['B']).T@(pt-truth))
    return dict(r,mean_level=x.mean(0),error_robot=np.array(samples[0]['B']).T@e.mean(0),
                error_level=e.mean(0),horizontal=np.linalg.norm(e[:,:2],axis=1).mean(),
                vertical=np.abs(e[:,2]).mean(),distance=np.linalg.norm(e,axis=1).mean(),
                spread=np.linalg.norm(x.std(axis=0,ddof=1)) if len(x)>1 else None)

def sheet(rows,out):
    labels=['Far colour','Far left','Near colour','Near left']
    w,h=197,145
    canvas=np.full((h*len(rows)+46,w*4+154,3),31,np.uint8)
    def label(t,x,y): cv2.putText(canvas,t,(x,y),cv2.FONT_HERSHEY_SIMPLEX,.58,(242,242,242),1,cv2.LINE_AA)
    for j,s in enumerate(labels): label(s,160+j*w,30)
    for i,(key,views) in enumerate(rows.items()):
        y=46+i*h
        label(key,9,y+73)
        for j,(d,s) in enumerate(views):
            for k,f in enumerate(('d4050.jpg','left0.png')):
                u,v=s['uv_left' if k else 'uv']
                im=cv2.imread(str(d/f))
                crop=cv2.getRectSubPix(im,(118,86),(float(u),float(v)))
                crop=cv2.resize(crop,(192,140),interpolation=cv2.INTER_CUBIC)
                for dx,dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    cv2.line(crop,(96+dx*6,70+dy*6),(96+dx*17,70+dy*17),(0,225,255),2)
                x=154+(j*2+k)*w
                canvas[y:y+140,x:x+192]=crop
    cv2.imwrite(str(out/'marks.jpg'),canvas,[cv2.IMWRITE_JPEG_QUALITY,94])

def analyse(run,out):
    marks=read(out/'marks.json')
    panels={}
    rows=[]
    for k,(touch,off,*views) in marks.items():
        ref=read(run/touch/'review.json')
        truth=np.array(ref['tip'])+[*off,0]
        panels[k]=[]
        for band,(name,uv) in zip(['far','near'],views):
            d=run/name/'burst'
            a=[sample(run,d,uv,i) for i in range(5)]
            panels[k].append((d,a[0]))
            row=dict(target=k,band=band,view=name,touch=ref,offset=off,truth=truth,frames=a,
                     range_mm=np.linalg.norm(truth-a[0]['origin']),
                     truth_robot_mm=np.array(a[0]['B']).T@(truth+[0,0,1000*read(d/'pose.json')['table']]))
            for method in ['native','fs','literal']: row[method]=score(a,truth,method)
            rows.append(row)
    sheet(panels,out)
    dump(out/'measurements.json',rows)
    return rows

def diagnose(rows):
    # Each point is predicted without using either range of that landmark to fit the correction.
    p=np.array([r['fs']['mean_level'] for r in rows])
    t=np.array([r['truth'] for r in rows])
    o=np.array([r['frames'][0]['origin'] for r in rows])
    name=np.array([r['target'] for r in rows])
    v=p-o
    def fit(mask):
        return np.mean((t-p)[mask],0),np.sum(v[mask]*(t-o)[mask])/np.sum(v[mask]**2)
    bias,scale=fit(np.ones(len(rows),bool))
    res=[]
    for i,n in enumerate(name):
        b,s=fit(name!=n)
        res.append([np.linalg.norm(e-t[i]) for e in (p[i],p[i]+b,o[i]+s*v[i])])
    return dict(add_level_mm=bias,depth_multiplier=scale,heldout_mm=res,
                heldout_rms_mm=np.sqrt(np.mean(np.square(res),axis=0)))
def report(rows,out):
    import csv
    def vec(v): return ', '.join(f'{x:+.1f}' for x in v)
    cols=['target','band','range_mm','method','n','coverage','dx','dy','dz','horizontal','vertical','distance','spread']
    table=['| Landmark | Range mm | Depth | Δx, Δy, Δz mm | H | V | 3D | SD | Valid | Frames |',
           '|---|---:|---|---:|---:|---:|---:|---:|---:|---:|']
    with (out/'summary.csv').open('w') as f:
        writer=csv.writer(f)
        writer.writerow(cols)
        for r in rows:
            for k in ('native','fs','literal'):
                m=r[k]
                nums=[m.get(c) for c in ['horizontal','vertical','distance','spread']]
                writer.writerow([r['target'],r['band'],r['range_mm'],k,m['n'],m['coverage'],*m.get('error_robot',[None]*3),*nums])
                if k=='literal': continue
                fmt=lambda x: '—' if x is None else f'{x:.1f}'
                values=[r['target'],str(round(r['range_mm'])),'FS' if k=='fs' else 'Native',vec(m['error_robot']) if m['n'] else '—',*map(fmt,nums),f"{m['coverage']*100:.1f}%",str(m['n'])+'/5']
                table.append('| '+' | '.join(values)+' |')
    (out/'table.md').write_text('\n'.join(table)+'\n')
    diag=diagnose(rows)
    unique={s['time']:s for r in rows for s in r['frames']}
    mapped=[np.linalg.norm(np.subtract(s['uv'],s['uv_left'])) for r in rows for s in r['frames']]
    diff=[np.linalg.norm(np.subtract(r['fs']['mean_level'],r['literal']['mean_level'])) for r in rows]
    diag.update(n_unique=len(unique),median_s=np.median([s['seconds'] for s in unique.values()]),
                pixel_shift=[min(mapped),max(mapped)],literal_change=[min(diff),np.median(diff),max(diff)],
                literal_max_target=rows[np.argmax(diff)]['target'],minimum_ncc=min(s['ncc'] for r in rows for s in r['frames']))
    dump(out/'diagnostics.json',diag)
if __name__=='__main__' and sys.argv[1] in ['score','report']:
    out=Path(sys.argv[3])
    report(analyse(Path(sys.argv[2]),out) if sys.argv[1]=='score' else read(out/'measurements.json'),out)
