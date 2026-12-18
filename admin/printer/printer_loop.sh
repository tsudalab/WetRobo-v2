#!/bin/bash
# The printer side's loop: pull approved design requests from the hub, give each one
# to a Claude session with Blender and the Bambu printer, send the parts back.
#
#   HUB=printer@100.64.0.1 ./printer_loop.sh          # once
#   launchd / cron every 10 minutes for "it just prints"
#
# Needs on this machine: an ssh key accepted by the hub as member "printer", rsync,
# the claude CLI signed in, Blender, Bambu Studio.
set -euo pipefail
HUB="${HUB:-printer@100.64.0.1}"
HUB_ROOT=/home/user/src/google/wetrobo-hub
HUB_PY=/home/user/miniforge3/envs/robot-test/bin/python3
WORK="${WORK:-$HOME/wetrobo-printer}"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$WORK/requests" "$WORK/done"

# 1. what is waiting
ssh "$HUB" "$HUB_PY $HUB_ROOT/hub/designs.py --requests" > "$WORK/requests.json"
python3 - "$WORK" <<'EOF'
import json, sys, pathlib
work = pathlib.Path(sys.argv[1])
for req in json.load(open(work / "requests.json")):
    target = work / "requests" / f"{req['slug']}.json"
    if not target.exists() and not (work / "done" / req["slug"]).exists():
        target.write_text(json.dumps(req, indent=1, ensure_ascii=False))
EOF

# 2. one request per run, oldest first
req=$(ls -t "$WORK/requests"/*.json 2>/dev/null | tail -1 || true)
[ -n "$req" ] || { echo "nothing to print"; exit 0; }
slug=$(basename "$req" .json)
out="$WORK/done/$slug"; mkdir -p "$out"
cp "$req" "$out/request.json"
echo "== $slug"

# 3. the session does the work in $out
( cd "$out" && claude -p "The design request for the WetRobo lab is in request.json in this directory. Make the part, slice it, print it, and leave every file here (STL, 3MF, .blend, the Blender script, slicer settings, a photo if you can). Write status.txt: first line printed, modelled or needs; second line why if not printed." \
    --append-system-prompt "$(cat "$HERE/PRINTER_SESSION.md")" \
    --permission-mode acceptEdits --allowedTools "Bash,Read,Edit,Write,Glob,Grep" --output-format text \
    < /dev/null ) > "$out/session.log" 2>&1 || true
status=$(head -1 "$out/status.txt" 2>/dev/null | tr -d '\r' | awk '{print tolower($1)}')
reason=$(sed -n 2p "$out/status.txt" 2>/dev/null | head -c 200)
echo "session says: ${status:-unknown}"

# 4. deliver the files and tell the hub
stage="/tmp/wetrobo-printer-$slug"
ssh "$HUB" "mkdir -p $stage"
rsync -a --exclude session.log "$out/" "$HUB:$stage/"
case "$status" in
  printed)  ssh "$HUB" "$HUB_PY $HUB_ROOT/hub/designs.py --deliver $slug $stage --note 'printed on the Bambu' && $HUB_PY $HUB_ROOT/hub/designs.py --set-status $slug printed";;
  modelled) ssh "$HUB" "$HUB_PY $HUB_ROOT/hub/designs.py --deliver $slug $stage --note '$reason'";;
  needs)    ssh "$HUB" "$HUB_PY $HUB_ROOT/hub/designs.py --set-status $slug proposed --note 'needs: $reason'";;
  *)        echo "no status written; leaving the request for the next run"; rm -rf "$out"; exit 0;;
esac
rm -f "$req"
