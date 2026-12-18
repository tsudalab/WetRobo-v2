"""Read installed config factory and model/URDF limits without robot construction.

Checked 2026-10-12. Imports only piperlib's RobotConfigFactory, never
PiperJointController or ArmNode. Factory defaults come from the installed native
binary. An already-running controller instance is NOT introspected: ConeE lacks
a read-only getter for its private controller config. Active settings are inferred
from the source initialization path and explicitly labelled as such.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import xml.etree.ElementTree as ET


def evidence(path):
    return {'path':str(path.resolve()),'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--hub-root',type=Path,required=True)
    parser.add_argument('--arm',required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    profile_path=args.hub_root/'arms'/f'{args.arm}.json'
    profile=json.loads(profile_path.read_text());kit=Path(profile['checkout'])
    if profile.get('side')!='right':raise ValueError('This audited ConeE mapping currently covers right arm only')
    urdf=kit/'robot/arm/urdf/piper_description_left.xml'
    mjcf=kit/'robot/cone-e-description/robot-welded-base-and-lift.mjcf'
    urdf_joint=ET.parse(urdf).getroot().find("joint[@name='joint6']")
    urdf_limits=[float(urdf_joint.find('limit').get(k)) for k in ('lower','upper')]
    mjcf_joint=ET.parse(mjcf).getroot().find(".//joint[@name='left_arm_joint6']")
    model_limits=[float(v) for v in mjcf_joint.get('range').split()]
    import piperlib
    from piperlib import RobotConfigFactory
    config=RobotConfigFactory.get_instance().get_config('piper')
    extension_path=Path(sys.modules['piperlib.piperlib'].__file__)
    controller_limits=[float(config.joint_pos_min[5]),float(config.joint_pos_max[5])]
    intersection=[max(v[0] for v in (urdf_limits,model_limits,controller_limits)),
                  min(v[1] for v in (urdf_limits,model_limits,controller_limits))]
    result={'kind':'readonly_joint6_limit_source_intersection','created_unix_s':time.time(),
        'hardware_calls':False,'controller_constructed':False,'active_instance_config_read':False,
        'profile':evidence(profile_path),'arm_side':profile['side'],
        'source_initialization_mapping':'ConeE.right_arm -> ArmNode(is_left_arm=False) -> piper_description_left.xml',
        'driver_urdf':{**evidence(urdf),'joint_type':urdf_joint.get('type'),'joint6_limits_rad':urdf_limits},
        'hub_ik_mjcf':{**evidence(mjcf),'joint6_limits_rad':model_limits},
        'installed_binary_factory':{'module_file':str(Path(piperlib.__file__).resolve()),
            'native_extension':evidence(extension_path),
            'joint6_limits_rad':controller_limits,'joint_dof':config.joint_dof,
            'motor_id':list(config.motor_id),'factory_urdf_path':config.urdf_path,
            'source_armnode_overrides':['urdf_path','gripper_on if native','joint_vel_max','controller timing/gains/gravity/interpolation'],
            'joint_position_bounds_overridden_in_ArmNode_source':False},
        'conservative_joint6_intersection_rad':intersection,
        'interpretation':[
            'Controller command clamp uses its RobotConfig position bounds, not URDF joint limits.',
            'Local source passes URDF to inverse-dynamics model; no source intersection with URDF limits is performed there.',
            'Installed factory values are verified in this Python process; exact already-running instance values remain inaccessible via current ConeE getters.',
            'Assuming active process follows audited initialization source, its joint6 command clip equals installed factory +/-2.95 rad.',
            'Intersect these independently specified intervals for an explicit conservative software limit; do not infer physical drivability or authorize motion from it.',
        ],
        'needed_runtime_accessor':'Read-only ConeE.get_right_driver_config should return serializable piper.get_robot_config bounds and urdf_path; do not serialize the controller or instantiate a second CAN controller.'}
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
