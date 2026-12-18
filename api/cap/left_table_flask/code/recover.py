"""Recover a missing stroke receipt from saved photos and actual endpoint poses.
The elapsed time includes the delay until re-observation. No movement or replay.
"""
from cycle import np, Rotation, evidence, read, dump, Path, sys

def recover(root, name, after, holder):
    d=root/name
    row=read(d/'intent.json')
    b=read(d/'regrip/pose.json')
    a=read(root/after/'actual.json')
    h=read(root/holder/'actual.json')
    up=np.array(row['out'])
    dr=Rotation.from_matrix(np.array(a['T'])[:3,:3]@np.array(b['T'])[:3,:3].T)
    row.update(after=a,body_end=h,end=a['time'],recovered=[after,holder],
               angle=float(np.rad2deg(dr.as_rotvec()@(-up))),
               rise=float(np.subtract(a['tip'],b['tip'])@up))
    frames=[dict(camera=p.name.split('-')[0],t=float(p.stem.split('-')[1]),file=p.name)
            for p in sorted(d.glob('*-*.jpg'))]
    evidence(d,dict(frames=frames),read(root/'setup.json'))
    dump(d/'step.json',row)
    print('Recovered wrist rotation',row['angle'],'mm',row['rise'])

if __name__=='__main__':
    recover(Path(sys.argv[1]),*sys.argv[2:])
