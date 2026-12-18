"""Renew this member's existing arm lease without displaying its secret, 2026-10-12."""
import argparse
import json
import sys
from pathlib import Path

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root',type=Path,required=True)
    p.add_argument('--arm',required=True)
    args=p.parse_args()
    sys.path.insert(0,str(args.hub_root))
    from hub import identity,leases
    token=identity.load_token(args.arm)
    if not token: raise RuntimeError('No member token; acquire through the hub')
    result=leases.renew(args.arm,token)
    print(json.dumps({'arm':args.arm,'renewed':bool(result)}))

if __name__=='__main__': main()
