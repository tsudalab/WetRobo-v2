"""Check the real one-call MCP image response without motion, 2026-10-22."""
import argparse
import base64
import json
from pathlib import Path
import sys

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--hub-root', type=Path, required=True)
p.add_argument('--arm', required=True)
p.add_argument('--cameras', nargs='+', required=True)
p.add_argument('--output', type=Path, required=True)
a = p.parse_args()
sys.path.insert(0, str(a.hub_root))
from hub.mcp_server import respond
response = respond({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
    'params': {'name': 'snapshot_all', 'arguments': {'arm': a.arm, 'cameras': a.cameras, 'agent': 'labowner'}}})
result = response['result']
if result.get('isError'):
    raise RuntimeError(result)
blocks = result['content']
payload = json.loads(next(b['text'] for b in blocks if b['type'] == 'text'))
images = [b for b in blocks if b['type'] == 'image']
assert len(images) == 1 and images[0]['mimeType'] == 'image/png'
assert base64.b64decode(images[0]['data']) == Path(payload['snapshot']['image']).read_bytes()
assert [f['camera'] for f in payload['frames']] == a.cameras
assert all(Path(f['raw']).exists() for f in payload['frames'])
assert all((Path(f['observation'])/'frame.npz').exists() for f in payload['frames'])
assert payload['hardware_motion'] is False
a.output.parent.mkdir(parents=True, exist_ok=True)
a.output.write_text(json.dumps(payload, indent=2)+'\n')
print(json.dumps(payload))
