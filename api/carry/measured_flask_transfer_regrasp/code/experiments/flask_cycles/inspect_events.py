"""Read recent hub lease/stop events after an interrupted recorder, 2026-10-13.

No actuator calls. A stop after task start is final and forbids continuation.
"""
import argparse,json,sys
from pathlib import Path


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--since',type=float,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args();sys.path.insert(0,str(a.hub_root))
    from hub import leases
    events=[e for e in leases.recent_events(200) if e['unix_s']>=a.since]
    result={'events':events,'stop_events':[e for e in events if e['kind']=='stop']}
    a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))


if __name__=='__main__':main()
