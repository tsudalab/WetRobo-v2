"""Read-only saved-q/runtime-model hinge proof; never constructs Arm or a client.

Created 2026-10-12. Perturbs only a local FK model to measure whether joint6 is
axial for this registered tool. Does not assert hardware joint6 is enabled.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import numpy as np
from scipy.spatial.transform import Rotation


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--state-report',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    profile=json.loads((a.hub_root/'arms/arm1.json').read_text())
    sys.path.insert(0,str(a.hub_root));sys.path.insert(0,profile['checkout'])
    from robot.arm.ik_solver import SingleArmIK
    spec=importlib.util.spec_from_file_location('proposed_roll',Path(__file__).with_name('tool_roll.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    ik=SingleArmIK(str(Path(profile['checkout'])/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'),joint_names=[f'left_arm_joint{i}' for i in range(1,7)],ee_frame='left_arm_ee')
    q=np.array(json.loads(a.state_report.read_text())['before']['q_rad']);ik.init(q)
    def fk(x):ik.update_configuration(x);return ik.forward_kinematics()
    arm=SimpleNamespace(profile=profile,_fk_pose=fk);r0,_,jaw=m._pose(arm,q);records=[]
    for delta in [-.1,.1,1.47]:
        candidate=q.copy();candidate[5]+=delta;r,_,point=m._pose(arm,candidate)
        records.append({'q6_delta_rad':delta,'mounted_local_rotvec_rad':Rotation.from_matrix(r0.T@r).as_rotvec().tolist(),
            'jaw_displacement_m':float(np.linalg.norm(point-jaw)),
            'full_orientation_error_vs_positive_mounted_z_deg':m._angle(r,r0@Rotation.from_euler('z',delta).as_matrix())})
    result={'hardware_actions':False,'camera_actions':False,'runtime_driven_joints':profile['driven_joints'],
        'hardware_capability_asserted':False,'source_state':str(a.state_report),'records':records,
        'scope':'Local FK perturbation only; no profile mutation, actuator/controller construction or RPC calls.'}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))


if __name__=='__main__':main()
