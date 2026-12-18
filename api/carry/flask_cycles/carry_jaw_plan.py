"""Plan an axis-changing carry by measured jaw displacement, 2026-10-13.

Runtime mounted tool geometry converts desired jaw movement into a flange goal.
At most three read-only native predictions correct terminal jaw error. No joint
commands, actuator calls, tolerance relaxation or obstacle exclusions occur.
"""
import numpy as np
from scipy.spatial.transform import Rotation

def flange_for_jaw(jaw_target,mounted_rotation,jaw_offset):
    target=np.asarray(jaw_target,float);rotation=np.asarray(mounted_rotation,float);offset=np.asarray(jaw_offset,float)
    if target.shape!=(3,) or offset.shape!=(3,) or rotation.shape!=(3,3) or not np.isfinite([*target,*offset,*rotation.flatten()]).all():
        raise ValueError('Finite runtime jaw geometry required')
    return target-rotation@offset

def plan_jaw_carry(arm,delta,axis):
    from hub import clearance
    from validate_pose import plan_pose,_pose
    delta=np.asarray(delta,float);axis=np.asarray(axis,float)
    if delta.shape!=(3,) or axis.shape!=(3,) or not np.isfinite([delta,axis]).all() or np.linalg.norm(axis)<1e-8:
        raise ValueError('Finite displacement and nonzero tool axis required')
    axis=axis/np.linalg.norm(axis);q0=arm.q().copy()
    current_rotation,current_origin=clearance.link6_pose(arm)
    offset=np.asarray(arm.profile['tool']['jaw_point_link6_m'],float)
    current_jaw=current_origin+current_rotation@offset;target=current_jaw+delta
    wanted_site=arm._rotation_pointing(axis)
    fixed=Rotation.from_euler('xyz',clearance.SITE_IN_LINK6).as_matrix().T
    mount=Rotation.from_euler('z',arm.profile['tool'].get('mount_rotation_deg',0),degrees=True).as_matrix()
    goal=flange_for_jaw(target,wanted_site@fixed@mount,offset)
    history=[]
    try:
        for attempt in range(3):
            if np.max(abs(arm.q()-q0))>.0015:raise ValueError('Current pose changed during jaw carry planning')
            plan=plan_pose(arm,goal,axis)
            origin,site=_pose(arm,np.asarray(plan['nominal_terminal_q']))
            predicted=origin+site@fixed@mount@offset
            error=target-predicted
            history.append({'flange_goal_m':goal.tolist(),'predicted_jaw_m':predicted.tolist(),
                'jaw_error_m':error.tolist(),'jaw_error_norm_m':float(np.linalg.norm(error)),
                'native_plan_valid':plan['valid'],'native_reasons':plan['reasons']})
            if plan['valid'] and np.linalg.norm(error)<=.0015:break
            if attempt<2:goal=goal+error
        evidence={'ok':bool(plan['valid'] and np.linalg.norm(error)<=.0015),
            'method':'Measured mounted jaw target; bounded native terminal prediction correction',
            'jaw_before_m':current_jaw.tolist(),'jaw_goal_m':target.tolist(),
            'requested_jaw_delta_m':delta.tolist(),'requested_tool_axis':axis.tolist(),
            'runtime_jaw_offset_m':offset.tolist(),'runtime_mount_rotation_deg':arm.profile['tool'].get('mount_rotation_deg',0),
            'flange_goal_m':goal.tolist(),'predicted_jaw_delta_m':(predicted-current_jaw).tolist(),
            'predicted_jaw_error_m':float(np.linalg.norm(error)),'jaw_tolerance_m':.0015,
            'history':history,'hardware_actions':False}
        return goal,plan,evidence
    finally:arm.ik.update_configuration(q0)
