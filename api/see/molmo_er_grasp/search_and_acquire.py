"""Search existing APIs, then take the normal own lease; 2026-10-28.

Reuse audit: find_api(calls=['find_api', 'acquire_arm']) returned no
composition. Also inspected hub.cli.cmd_acquire: it acquires a lease without
the MCP handover/reset or a catalog result. Call hub.apis.search and the existing
MCP tool_acquire_arm implementations rather than copying either operation;
the latter measures the current arm and performs its normal zero/home reset.
No pose, search result, or robot state is assumed by this orchestration.
"""
import argparse
import json
from pathlib import Path
import sys


def search_and_acquire(query, lease_args, *, limit=3, search=None, acquire=None):
    if search is None:
        from hub.apis import search
    if acquire is None:
        from hub.mcp_server import tool_acquire_arm as acquire
    found = search(query=query, limit=limit)
    lease = acquire(lease_args)
    return {'find_api': found, 'acquire_arm': lease}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--hub-root', required=True)
    p.add_argument('--query', required=True)
    p.add_argument('--arm', required=True)
    p.add_argument('--agent', required=True)
    p.add_argument('--purpose', required=True)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--ttl-s', type=float, default=1200)
    a = p.parse_args()
    sys.path.insert(0, a.hub_root)
    result = search_and_acquire(a.query, dict(arm=a.arm, agent=a.agent,
        purpose=a.purpose, ttl_s=a.ttl_s, reset=True))
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
