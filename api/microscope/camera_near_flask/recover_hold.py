"""Fresh public connection hold after an inspected communication failure, 2026-10-18.

Never retries a displacement. Caller first inspects live motion status.
"""
import argparse,json,sys
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--hub-root',type=Path,required=True);p.add_argument('--arm',required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();sys.path.insert(0,str(a.hub_root))
from hub.motion import Arm
from hub import identity,leases
arm=Arm(a.arm);token=identity.load_token(a.arm)
if not token:raise RuntimeError('Own lease required')
leases.renew(a.arm,token)
report=dict(before=arm.state())
try:report['hold']=arm.hold()
except Exception as e:report['error']=repr(e)
report['after']=arm.state();a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
