"""Put a directory away on the lab server, verified, before deleting it here.

For things that are old but not disposable — a project nobody has touched in
months, a backup, the trash. Unlike the archive, nothing is redacted and nothing is
shared: it goes to a directory only the operator can read (~/wetrobo-cold, mode
700), because these trees can hold keys and .env files and the point is to be able
to get them back exactly.

The tar stream is hashed as it is sent, the server hashes what it wrote, and the
local copy is removed only if the two match.

    python3 hub/coldstore.py ~/old-project                 # store, keep local
    python3 hub/coldstore.py ~/old-project --delete-after  # store, verify, remove
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from hub import shipper  # noqa: E402

from hub import registry  # noqa: E402

# "host:folder under its home" for experiments set aside: site/registry/site.json "archive" "cold"
HOST, _, REMOTE = (registry.site_value("archive", "cold") or "").partition(":")
LEDGER = ROOT / "state" / "coldstore.json"


def store(path: Path, delete_after: bool) -> dict:
    path = path.expanduser().resolve()
    if not HOST or not REMOTE:
        return {"stored": False, "error": 'no cold store is set for this lab: site/registry/site.json "archive" "cold"'}
    if not path.exists():
        return {"stored": False, "error": f"{path} does not exist"}
    name = f"{path.name}-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
    remote = f"~/{REMOTE}/{name}"
    tar = subprocess.Popen(["tar", "-C", str(path.parent), "-czf", "-", path.name],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    ssh = subprocess.Popen(["ssh", "-o", "BatchMode=yes", HOST,
                            f"umask 077 && mkdir -p ~/{REMOTE} && chmod 700 ~/{REMOTE.split('/')[0]} "
                            f"~/{REMOTE} && cat > {remote}.part && mv {remote}.part {remote} "
                            f"&& sha256sum {remote}"],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, env=shipper.ssh_env())
    digest, size = hashlib.sha256(), 0
    try:
        for block in iter(lambda: tar.stdout.read(1 << 20), b""):
            digest.update(block)
            size += len(block)
            ssh.stdin.write(block)
        ssh.stdin.close()
    except BrokenPipeError:
        # The connection dropped. Record it as unverified — the local copy is never
        # touched unless the server's checksum matches — instead of crashing.
        tar.kill()
    tar_rc = tar.wait()
    ssh.wait(timeout=7200)
    remote_sum = ssh.stdout.read().decode().split()[:1]
    ok = tar_rc == 0 and ssh.returncode == 0 and remote_sum == [digest.hexdigest()]
    result = {"path": str(path), "stored_as": f"{HOST}:{remote}", "bytes": size,
              "sha256": digest.hexdigest(), "verified": ok, "deleted": False,
              "unix_s": time.time()}
    if not ok:
        result["error"] = (tar.stderr.read().decode() + ssh.stderr.read().decode()).strip()[-300:]
    elif delete_after:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
        result["deleted"] = True
    ledger = json.loads(LEDGER.read_text()) if LEDGER.is_file() else []
    ledger.append(result)
    LEDGER.write_text(json.dumps(ledger, indent=2) + "\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path)
    parser.add_argument("--delete-after", action="store_true")
    args = parser.parse_args()
    print(json.dumps(store(args.path, args.delete_after), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
