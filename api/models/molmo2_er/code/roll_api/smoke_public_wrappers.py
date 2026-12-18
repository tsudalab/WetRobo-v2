"""Smoke-test installed public roll capability refusals without constructing Arm.

Created 2026-10-12. Uses Arm.__new__, the runtime disabled profile, and traps every
state/stream access. It never opens an RPC client, captures a frame or moves a
joint. Run after applying the reviewed patch; refuses if joint6 is now enabled.
"""
import argparse
import json
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',default='arm1');p.add_argument('--output',type=Path);a=p.parse_args()
    sys.path.insert(0,str(a.hub_root))
    from hub.motion import Arm
    from hub.tool_roll import ToolRollRefused
    profile=json.loads((a.hub_root/'arms'/f'{a.arm}.json').read_text())
    if 5 in profile.get('driven_joints',[]):
        raise RuntimeError('This smoke test is only for the disabled capability; no API calls performed')
    arm=Arm.__new__(Arm);arm.profile=profile;arm.name=a.arm
    def forbidden(*args,**kwargs):raise AssertionError('State/stream access before disabled-capability refusal')
    arm.q=forbidden;arm.gripper=forbidden;arm._stream=forbidden;arm._fk_pose=forbidden
    messages={}
    for method in ('plan_tool_roll','roll_tool'):
        try:getattr(arm,method)(30,'side')
        except ToolRollRefused as exc:
            if 'driven_joints' not in str(exc):raise
            messages[method]=str(exc)
        else:raise AssertionError('Disabled capability unexpectedly succeeded')
    result={'ok':True,'hardware_calls':False,'rpc_constructed':False,'arm_constructed':False,
            'tested_class_module':sys.modules[Arm.__module__].__file__,
            'tested_roll_module':sys.modules[ToolRollRefused.__module__].__file__,
            'runtime_driven_joints':profile.get('driven_joints'),'refusals':messages}
    if a.output:a.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
