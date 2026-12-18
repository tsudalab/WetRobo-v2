"""Read-only source/process evidence for joint-6 capability, 2026-10-12.

Reads exact local source excerpts, profile and already-running process maps.
Does not import a robot driver, construct Arm, send CAN/RPC, acquire a lease,
or test physical movement. Local source and loaded binary identity are distinct.
Re-run after controller/profile changes; recorded support is not hardware proof.
"""
import argparse
import hashlib
import json
from pathlib import Path
import time


def excerpt(path, start, stop, claim):
    data=path.read_bytes();lines=data.decode().splitlines()
    return {'path':str(path.resolve()),'sha256':hashlib.sha256(data).hexdigest(),
            'start_line':start,'end_line':stop,'claim':claim,
            'text':'\n'.join(f'{i+1}: {lines[i]}' for i in range(start-1,min(stop,len(lines))))}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--piperlib-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();hub=a.hub_root;lib=a.piperlib_root
    profile_path=hub/'arms'/f'{a.arm}.json';profile=json.loads(profile_path.read_text())
    kit=Path(profile['checkout'])
    specs=[
        (profile_path,59,68,'Registry asserts q6 welded/nontracking and drives indices0..4; this is a policy/record, not a new physical test.'),
        (hub/'hub/motion.py',270,276,'Public move_to exposes tool_axis, not independent tool roll.'),
        (hub/'hub/motion.py',325,345,'Current public IK explicitly restores q6 to measured start after solving.'),
        (hub/'hub/motion.py',208,225,'Hub dispatches its six-vector target through existing guarded RightJointMotion.'),
        (kit/'rollout/right_joint_motion.py',21,40,'Gain/torque arrays and vector validation include six joints.'),
        (kit/'rollout/right_joint_motion.py',119,135,'Tracking error is max joint error; torque strikes retain existing limits.'),
        (kit/'rollout/right_joint_motion.py',208,229,'Streaming sends complete command; no-response test is whole-arm maximum motion, not per joint.'),
        (kit/'rollout/right_joint_motion.py',247,257,'Final explicit accuracy check is Cartesian position, not wrist roll.'),
        (kit/'robot/cone_e.py',1,10,'Active ConeE source imports robot.arm.arm, not alternate arm_piper_control backend.'),
        (kit/'robot/cone_e.py',194,205,'RPC setter forwards complete joint_target to ArmNode.'),
        (kit/'robot/arm/arm.py',162,179,'ArmNode configures six gains/velocities and constructs PiperJointController.'),
        (kit/'robot/arm/arm.py',229,235,'ArmNode forwards entire joint_target into JointState.pos and set_joint_cmd without q6 truncation.'),
        (kit/'robot/arm/ik_solver.py',18,36,'IK includes all six named joints and actuators.'),
        (kit/'robot/cone-e-description/robot-welded-base-and-lift.mjcf',250,260,'Model joint6 is a z-axis hinge with range -3..3; model filename does not imply welded wrist.'),
        (kit/'robot/cone-e-description/robot-welded-base-and-lift.mjcf',401,408,'Model has joint6 position actuator.'),
        (kit/'robot/arm/urdf/piper_description_left.xml',386,402,'Driver URDF joint6 is revolute, limits +/-2.0944 rad, differing from MJCF range.'),
        (lib/'include/app/config.h',78,91,'Piper controller configuration has six DoFs and motor IDs0..5.'),
        (lib/'src/app/controller_base.cpp',395,420,'Sender loop visits all configured joints and calls send_motor_cmd for each.'),
        (lib/'src/hardware/piper_can.cpp',249,270,'CAN encoder accepts motor ID5; ID0x15A+5=0x15F is wrist channel.'),
        (lib/'src/hardware/piper_can.cpp',98,119,'Feedback handles the final position pair, including sixth joint.'),
    ]
    evidence=[excerpt(*spec) for spec in specs]
    state_path=hub/'state'/f'coned_{a.arm}.json'
    process_state=json.loads(state_path.read_text());pid=process_state.get('pid')
    maps_path=Path('/proc')/str(pid)/'maps';maps=[]
    if maps_path.exists():
        maps=sorted({line.split()[-1] for line in maps_path.read_text().splitlines() if 'piperlib/' in line})
    binaries=[{'path':path,'sha256':hashlib.sha256(Path(path).read_bytes()).hexdigest()} for path in maps if Path(path).is_file()]
    output={'kind':'joint6_readonly_capability_audit','created_unix_s':time.time(),
        'hardware_calls':False,'arm':a.arm,'registered_driven_joints':profile['driven_joints'],
        'registered_note':profile.get('driven_joints_note'),
        'conclusions':{
            'public_independent_roll_currently_exposed':False,
            'explicit_q6_freeze_in_public_move_to':True,
            'five_joint_truncation_found_in_executor_or_backend_source':False,
            'local_backend_source_can_encode_sixth_joint':True,
            'model_joint6_welded':False,
            'physical_joint6_drivability':'UNVERIFIED by this audit; registry reports earlier no-response, not independent physical diagnosis',
            'loaded_binary_matches_local_source':'UNVERIFIED; paths/hashes recorded, no reproducible build match performed',
            'can_add_cartesian_orientation_api':'Software feasible, but capability gating and measured orientation feedback required; API alone does not establish functioning sixth motor',
        },
        'evidence':evidence,
        'loaded_process_evidence':{'state_file':str(state_path),'state_timestamp_unix_s':process_state.get('unix_s'),
            'pid_from_state':pid,'proc_maps_exists':maps_path.exists(),'loaded_piperlib_binaries':binaries,
            'note':'Old coned state is PID provenance, not a current motion/health measurement.'},
        'guarded_api_requirements':[
            'Express desired closing direction or full mounted-tool rotation in Cartesian terms; never expose task joint replay.',
            'Keep unknown q6 capability unavailable for automatic six-DoF dispatch until an explicit guarded diagnostic verifies response.',
            'Existing five-driven-joint mode may solve a coupled orientation task and report its real residual; do not claim arbitrary roll.',
            'Measure closing-axis or full rotation residual at completion; XYZ accuracy cannot establish pure roll success.',
            'Check response of the specifically commanded orientation/joint component; other joints moving must not hide a stuck q6.',
            'Preserve lease, joint/torque/tracking limits, workspace, measured-opening rotating tool sweep and finally-hold cleanup.',
            'Resolve the q6 limit mismatch between active MJCF, driver URDF and controller configuration before general roll motion.',
            'Keep prior no-response as evidence to investigate, not proof of mechanical welding or proof of safe actuation.',
        ],
        'not_done':['No physical test, fresh state RPC, CAN diagnostics, registry correction or shared-code patch.',
                    'No historical failure log reconstruction; registry prose source was not independently verified.']}
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(output,indent=2)+'\n')
    print(json.dumps({'output':str(a.output),'conclusions':output['conclusions'],
                      'loaded_piperlib_paths':maps},indent=2))


if __name__=='__main__':main()
