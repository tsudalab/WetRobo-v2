"""Summarize study.contact_samples, save a time-matched image for tactile onset review."""
from paired import Path, read, dump, np, sys, json, cv2

def review(run, name, at=None):
    d=run/name
    c=read(d/'contacts.json')
    r=read(d/'result.json')['result']
    tr=np.array(c['trace'])
    t=np.array(c['torque'])
    log=Path(r['motion_log'])
    f=d/'start.json'
    if not f.exists():
        dump(f,next(row['unix_s'] for row in map(json.loads,log.open()) if row['phase'] in ['pre_step','step','final_settle'] and 'q' in row))
    start=read(f)
    j=tr[:,3].argmin()
    ts=c['onset_s'] if at is None else at
    if ts is not None: j=abs(tr[:,0]-ts).argmin()
    obj=dict(name=name,elapsed=tr[j,0],timestamp=start+tr[j,0],tip=tr[j,1:4],detected=c['tip'],manual=at,minimum=c['minimum_tip_mm'])
    print('t, xyz, joint 2 3 5 torques')
    for i in range(0,len(t),max(1,len(t)//14)):
        print(*np.round([*tr[i,:4],*t[i,[1,2,4]]],2))
    print(name,'sample',tr[j,:4].round(2),'detected',c['onset_s'])
    for cam in ['side','d405']:
        pic=min((run/(name+'-frames')).glob(cam+'-*.jpg'),key=lambda p:abs(float(p.stem.split('-')[1])-obj['timestamp']))
        im=cv2.imread(str(pic))
        if cam=='side': im=cv2.rotate(im,cv2.ROTATE_90_CLOCKWISE)
        cv2.imwrite(str(d/(cam+'-contact.jpg')),im)
        obj[cam]=str(pic)
    dump(d/'review.json',obj)
if __name__=='__main__': review(Path(sys.argv[1]),sys.argv[2],float(sys.argv[3]) if len(sys.argv)>3 else None)
