"""Review an empty closure, reopen and lower by a reviewed depth; 2026-10-23.

Uses the existing backend release/lower/capture APIs. Does not resume the failed
loop, close again, or certify the new grasp. Re-measure if lateral alignment failed.
"""
import argparse
import time
from pathlib import Path
import numpy as np
from cap_loop import read, save, validate_review
from hub_backend import HubBackend, empty_hover_target


def recover(config, run, depth_m=None, review=None, retreat_m=None, lateral_delta=(0,0,0), toward_camera_m=0.):
    b=HubBackend.from_config(read(config));run=Path(run);path=run/'report.json'
    if review is None:
        if path.exists():
            previous=read(path)
            if previous['status']!='needs_review' or previous['binding']!=b.binding():
                raise ValueError('Only undispatched unchanged recovery review can refresh')
            b.assert_unchanged(previous['before'])
        else:run.mkdir(parents=True,exist_ok=False)
        state=b.state()
        if state['gripper_ratio']>b.arm.profile['gripper']['empty_closed_ratio']+.02:
            raise ValueError('Measured empty closure required')
        output=run/(f'refresh-{time.time_ns()}' if path.exists() else 'before')
        result=dict(status='needs_review',before=state,binding=b.binding(),evidence=b.capture(output))
        save(path,result);return result
    result=read(path)
    if result['status']!='needs_review' or result['binding']!=b.binding():
        raise ValueError('Unchanged undispatched recovery required')
    validate_review(read(review),result['evidence'],'lower','observed',time.time())
    b.assert_unchanged(result['before'])
    if (depth_m is None)==(retreat_m is None):raise ValueError('Choose depth correction or empty retreat')
    if depth_m is not None and not .01<=depth_m<=.02:raise ValueError('Reviewed 10--20 mm depth hypothesis required')
    if retreat_m is not None and not .03<=retreat_m<=.06:raise ValueError('Reviewed 30--60 mm retreat required')
    lateral=np.asarray(lateral_delta,float)
    if toward_camera_m:
        if not np.isfinite(toward_camera_m) or abs(toward_camera_m)>.04 or np.linalg.norm(lateral):
            raise ValueError('Choose one finite camera-plane shift of at most40mm')
        from hub import vision
        ray=vision.to_robot(b.config['camera'],np.array([[0.,0.,0.],[0.,0.,1.]]))
        toward=ray[0]-ray[1];up=-np.asarray(b.arm.down_axis());up/=np.linalg.norm(up)
        toward-=up*(toward@up)
        if np.linalg.norm(toward)<.1:raise ValueError('Camera direction nearly vertical')
        lateral=toward_camera_m*toward/np.linalg.norm(toward)
    if (lateral.shape!=(3,) or not np.isfinite(lateral).all() or np.linalg.norm(lateral)>.04
            or abs(lateral@np.asarray(b.arm.down_axis()))>1e-5):
        raise ValueError('Reviewed lateral hypothesis must be perpendicular to vertical and <=40mm')
    if retreat_m is not None and np.linalg.norm(lateral):raise ValueError('Retreat has no lateral correction')
    b.setup_data=dict(axis=result['before']['axis'])
    if retreat_m is None:
        goal=np.asarray(result['before']['ee_xyz_m'])+np.asarray(b.arm.down_axis())*depth_m+lateral
    else:
        hover=empty_hover_target(result['before']['ee_xyz_m'],b.setup_data['axis'],b.arm.down_axis(),
            b.arm.profile['tool']['jaw_point_link6_m'],retreat_m,b.config['empty_hover_deviation_deg'])
        b.setup_data.update(hover);goal=np.asarray(hover['hover_m'])
    result.update(status='inflight',depth_hypothesis_m=depth_m,lateral_hypothesis_m=lateral.tolist(),retreat_m=retreat_m,review=read(review));save(path,result)
    try:
        b._lease()
        result['release']=b.release();save(path,result)
        result['translation']=(b.lower if retreat_m is None else b.lift)(goal.tolist());save(path,result)
        result['status']='needs_grasp_review'
    except Exception as exc:
        result.update(status='fault',error=str(exc),failure_receipt=getattr(exc,'report',{}))
        b.hold()
    finally:
        result['after']=b.state()
        save(path,result)
        try:result['after_views']=b.capture(run/'after')
        except Exception as exc:result.update(status='fault',capture_error=str(exc))
        save(path,result)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True);p.add_argument('--run',required=True)
    p.add_argument('--depth-m',type=float);p.add_argument('--review')
    p.add_argument('--retreat-m',type=float)
    p.add_argument('--lateral-delta',nargs=3,type=float,default=[0,0,0])
    p.add_argument('--toward-camera-m',type=float,default=0.)
    a=p.parse_args();r=recover(a.config,a.run,a.depth_m,a.review,a.retreat_m,a.lateral_delta,a.toward_camera_m)
    print(r['status'])


if __name__=='__main__':main()
