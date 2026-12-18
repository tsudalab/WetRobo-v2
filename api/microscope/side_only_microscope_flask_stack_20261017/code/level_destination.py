"""Optimize public tool pointing for a level carried flask, 2026-10-17.

Read-only diagnostic of paired_reach hypotheses. Search pointing direction and
cap position while preserving the carried support normal and body-centre goal.
Uses only the unchanged public move predictor; never sends joints or motion.
Successful numerical candidates still require fresh source/route/payload audit.
"""
import argparse
import json
from pathlib import Path
import sys
import numpy as np
from scipy.optimize import least_squares
from scipy.spatial.transform import Rotation


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--paired',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--closing-limit-deg',type=float,default=90)
    p.add_argument('--minimum-vertical',type=float,default=-1)
    p.add_argument('--lift-m',type=float,default=0,help='Read-only destination hover height above the support')
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'molmo_er_grasp'))
    from hub.motion import Arm
    from hub import clearance
    from validate_pose import plan_pose
    arm=Arm(a.arm);data=json.loads(a.paired.read_text())
    ratio=arm.gripper();gains={(i,s):arm._gain(i,s) for i in range(3) for s in (True,False)}
    up=np.array(arm.profile['frame']['vertical_m']);up/=np.linalg.norm(up)
    offset=arm.profile['tool']['jaw_point_link6_m'][2]
    fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    mount=Rotation.from_euler('z',arm.profile['tool']['mount_rotation_deg'],degrees=True).as_matrix()
    rel=np.array(data['source_cap_robot_m'])-data['source_centre_robot_m']
    bodygoal=np.array(data['destination_centre_robot_m'])+a.lift_m*up;results=[]
    for i,c in enumerate(data['candidates']):
        q=np.array(c['source_plan']['nominal_terminal_q']);arm.ik.update_configuration(q)
        pose=arm.ik.forward_kinematics();sr=pose.rotation().as_matrix()
        closing=sr@fixed@mount
        closing_tilt=float(np.degrees(np.arcsin(np.clip(abs(closing[:,1]@up),0,1))))
        if closing_tilt>a.closing_limit_deg or np.array(c['axis'])@up<a.minimum_vertical:continue
        class FrozenRPC:
            def __getattr__(self,name):
                if name==f'get_{arm.side}_ee_pose':return lambda:pose
                raise RuntimeError('No physical command: '+name)
        arm.rpc=FrozenRPC();arm.q=lambda:q.copy();arm.gripper=lambda:ratio;arm._gain=lambda j,s:gains[j,s]
        axis=np.array(c['axis']);goal=np.array(data['destination_cap_robot_m'])+a.lift_m*up-offset*axis
        initial=np.r_[np.arctan2(axis[1],axis[0]),np.arcsin(axis[2]),np.clip(goal,arm.wmin+1e-6,arm.wmax-1e-6)]
        def evaluate(x,details=False):
            az,el=x[:2];direction=np.array([np.cos(az)*np.cos(el),np.sin(az)*np.cos(el),np.sin(el)])
            plan=plan_pose(arm,x[2:],direction)
            arm.ik.update_configuration(plan['nominal_terminal_q'])
            end=arm.ik.forward_kinematics();rotation=end.rotation().as_matrix()@sr.T
            nominal_flange=np.array(plan['residuals']['nominal_terminal']['flange_m'])
            actual_axis=np.array(plan.get('tool_axis',direction))
            # Pointing residual is independently retained by plan.valid.
            cap=nominal_flange+offset*direction
            body=cap-rotation@rel
            residual=np.r_[(body-bodygoal)/.01,(rotation@up-up)/.1,
                plan['residuals']['nominal_terminal']['tool_axis_deg']/10]
            arm.ik.update_configuration(q)
            if details:return dict(plan=plan,body_error_m=float(np.linalg.norm(body-bodygoal)),
                tilt_deg=float(np.degrees(np.arccos(np.clip(up@(rotation@up),-1,1)))),axis=direction.tolist())
            return residual
        fit=least_squares(evaluate,initial,bounds=(np.r_[-np.inf,-np.pi/2,arm.wmin],np.r_[np.inf,np.pi/2,arm.wmax]),
            diff_step=2e-3,max_nfev=45,xtol=1e-5,ftol=1e-5,gtol=1e-5)
        closing=sr@fixed@mount
        closing_tilt=float(np.degrees(np.arcsin(np.clip(abs(closing[:,1]@up),0,1))))
        result=evaluate(fit.x,True);result.update(source_index=i,nfev=fit.nfev,source_axis=c['axis'],source_closing_tilt_deg=closing_tilt,lift_m=a.lift_m)
        results.append(result);a.output.write_text(json.dumps(results,indent=2)+'\n')
        print(json.dumps({k:v for k,v in result.items() if k!='plan'}|{'plan_valid':result['plan']['valid']}),flush=True)


if __name__=='__main__':main()
