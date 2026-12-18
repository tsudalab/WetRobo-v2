"""Check installed timed-grip dispatch without any robot calls, 2026-10-12."""
import argparse
import json
from pathlib import Path
import sys


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub import gripper_motion
    from hub.motion import Arm
    arm=Arm.__new__(Arm)
    calls=[]
    original=gripper_motion.grip
    def fake(instance,ratio,**kw):
        assert instance is arm
        calls.append({'ratio':ratio,**kw});return {'software_smoke':True}
    gripper_motion.grip=fake
    try:
        assert arm.grip(0,duration_s=1.)=={'software_smoke':True}
        assert calls==[{'ratio':0,'duration_s':1.,'settle_s':1.2}]
    finally:gripper_motion.grip=original
    result={'passed':True,'Arm_constructor_called':False,'hardware_calls':False,'calls':calls}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))


if __name__=='__main__':main()
