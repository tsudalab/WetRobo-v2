"""Fit a cap face in measured level mm from D405 FoundationStereo. 16 Dec 2026.
Extends stereo-depth-accuracy crown measurement to a reviewed disk. Check sign
against the side profile as in cap_rotation/review_body_vertical.rim_cant.
"""
from left import Path,getcam,read,dump,measure,map_pixel,np,cv2,norm
import json,sys

def neck(d,center,radius):
    meta=read(d/'d4050.json');C=getcam(d,'D')[0]
    z=np.load(d/'depth.npy')
    im=cv2.imread(str(d/'d4050.jpg'))
    px=map_pixel(meta,center)
    xyz,valid=measure(meta,z,px,True)
    point=C[:3,:3]@xyz+C[:3,3]
    yy,xx=np.mgrid[:z.shape[0],:z.shape[1]]
    keep=((xx-px[0])**2+(yy-px[1])**2<=radius**2)&np.isfinite(z)&(z>0)
    x,y=xx[keep],yy[keep]
    cloud=np.stack(((x-meta['cx'])/meta['fx'],(y-meta['cy'])/meta['fy'],np.ones(len(x))),axis=1)*z[keep,None]*1000
    pts=cloud@C[:3,:3].T+C[:3,3]
    _,_,vh=np.linalg.svd(pts-pts.mean(0),full_matrices=False)
    up=vh[-1]*np.sign(vh[-1,2])
    rms=float(np.std(pts@up))
    cv2.circle(im,tuple(center),radius,(0,240,255),1)
    cv2.drawMarker(im,tuple(center),(80,255,50),cv2.MARKER_CROSS,8,1)
    cv2.imwrite(str(d/'rim.jpg'),im)
    result=dict(top=point,outward=up,angle_deg=np.degrees(np.arccos(up[2])),rms_mm=rms,pixels=len(x),center=center,radius=radius)
    dump(d/'rim.json',result)
    print(d,'crown',point.round(2),'axis',up.round(3),'tilt',round(result['angle_deg'],2),'rms',round(rms,3))
    return result
if __name__=='__main__':
    for folder,x,y,r in json.loads(sys.argv[2]):neck(Path(sys.argv[1])/folder,[x,y],r)
