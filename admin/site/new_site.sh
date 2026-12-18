#!/usr/bin/env bash
# Bring up a new WetRobo bench (another lab, another machine) as part of the lab.
# Ubuntu 22.04, run as the user who will own the hub (not root):
#
#   git clone <this repository> wetrobo
#   bash wetrobo/admin/site/new_site.sh <site> --robot piper|so101
#
# This one clone is all it needs: nothing else of the lab is fetched.
#
# <site> is a plain word for the bench (e.g. labc). Safe to run again: it never resets
# a bench's own registry, arm profile, calibration or devices once written, and it
# moves nothing. After it: plug in the arm and the cameras, detect them, start the hub,
# bring the arm up with a person watching (docs/DEPLOY.md, "A new bench").
set -euo pipefail

SITE="${1:?usage: new_site.sh <site> --robot piper|so101}"
ROBOT=""
[ "${2:-}" = "--robot" ] && ROBOT="${3:-}"
case "$ROBOT" in piper|so101) ;; *) echo "say which arm: --robot piper or --robot so101"; exit 1;; esac
[[ "$SITE" =~ ^[a-z][a-z0-9_-]{1,30}$ ]] || { echo "site names are plain lowercase words"; exit 1; }

HUB="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"      # the clone this script is in
BASE="$(dirname "$HUB")"
[ -f "$HUB/hub/newsite.py" ] || { echo "run this from a clone of the repository: bash <clone>/admin/site/new_site.sh"; exit 1; }

echo "== 1. system packages (sudo once)"
sudo apt-get update -qq
sudo apt-get install -y -qq git acl curl build-essential cmake pkg-config libusb-1.0-0-dev \
     usbmuxd libimobiledevice-utils libimobiledevice6 can-utils
sudo usermod -aG dialout,plugdev "$USER" || true

echo "== 2. Python"
if [ ! -x "$HOME/miniforge3/bin/conda" ]; then
  curl -fsSL -o /tmp/miniforge.sh https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Linux-x86_64.sh
  bash /tmp/miniforge.sh -b -p "$HOME/miniforge3"
fi
source "$HOME/miniforge3/etc/profile.d/conda.sh"
conda env list | grep -q "^robot-test " || conda create -y -q -n robot-test python=3.10
conda activate robot-test
# the hub's own needs (both robots): firstbench's exact pip set, without re-resolving
# (a fresh resolve conflicts: opencv 4.12 asks for numpy 2, firstbench runs 1.26.4)
pip install -q --no-deps -r <(grep -v "piperlib" "$HUB/admin/site/requirements-robot-test.txt")
if [ "$ROBOT" = piper ]; then
  # the Piper's arm library builds against these, from conda-forge as on firstbench
  conda install -y -q -c conda-forge eigen=3.4.0 spdlog=1.16.0 pinocchio=3.8.0 pybind11=3.0.1 cmake libboost
  pip install -q scikit-build-core
  if ! python -c "import piperlib" 2>/dev/null; then
    [ -d "$BASE/piperlib" ] || git clone https://github.com/NYU-robot-learning/piperlib "$BASE/piperlib"
    CMAKE_PREFIX_PATH="$CONDA_PREFIX" pip install -q --no-build-isolation -e "$BASE/piperlib"
  fi
  python -c "import piperlib, piper_sdk, mink, mujoco, record3d; print('robot-test: ok (piper)')"
else
  # the SO-101's own stack (servos, kinematics, resident API) is the bench's own;
  # the hub talks to it over HTTP and needs none of it here
  python -c "import zmq, numpy, record3d; print('robot-test: ok (hub for so101)')"
fi
if [ ! -x "$HUB/vision-env/bin/python" ]; then
  python -m venv "$HUB/vision-env"
  "$HUB/vision-env/bin/pip" install -q --extra-index-url https://download.pytorch.org/whl/cpu \
      -r "$HUB/admin/site/requirements-vision.txt" || echo "  (segmentation env incomplete; SAM stays off)"
fi
mkdir -p "$HUB/models"
[ -f "$HUB/models/mobile_sam.pt" ] || curl -fsSL -o "$HUB/models/mobile_sam.pt" \
    https://github.com/ChaoningZhang/MobileSAM/raw/master/weights/mobile_sam.pt || true

echo "== 3. this bench's registry (written once, never reset)"
cd "$HUB"
# written key by key by hub/newsite.py: nothing of the lab this clone came from is kept (its archive, hosts,
# Slack channels, cameras, calibration, bench light, or anything measured on its arms), and the old layout's
# top-level links the units under api/ still use are made (they are outside git)
python3 hub/newsite.py "$SITE" --robot "$ROBOT"
# the bench's own files are tracked in the repository (home's copies); a pull must never
# touch this bench's (partnerlab, 2026-11-05: a pull after home committed its devices.json
# conflicted with the bench's cameras and the hub went down)
git ls-files -z site/README.md site/registry/devices.json site/registry/site.json site/registry/light.json \
    site/registry/calibration site/arms/arm*.json ROBOT.md | xargs -0 -r git update-index --skip-worktree 2>/dev/null || true

echo "== 4. the lab's knowledge and every agent's instructions"
python3 hub/sync.py --import-snapshot
# Codex works in the operator's hub workspace (a repository of its own, seeded from shared/):
# the hooks, promotion into shared/ and the find_api index act there, so what one session
# builds reaches the next (partnerlab, 2026-11-06: sessions started in the home folder or
# elsewhere carried nothing over)
MEMBER="$(id -un)"
WS="$(python3 -c "import sys; sys.path.insert(0, '.'); from hub import workspace; print(workspace.open_workspace('$MEMBER')['workspace'])")"
echo "workspace: $WS"
mkdir -p "$HOME/.codex"
grep -q "mcp_servers.wetrobo" "$HOME/.codex/config.toml" 2>/dev/null || printf \
  '\n[projects."%s"]\ntrust_level = "trusted"\n\n[mcp_servers.wetrobo]\ndefault_tools_approval_mode = "approve"\ncommand = "%s"\nargs = ["%s"]\n[mcp_servers.wetrobo.env]\nWETROBO_MEMBER = "%s"\n' \
  "$WS" "$HOME/miniforge3/envs/robot-test/bin/python3" "$HUB/hub/mcp_server.py" "$MEMBER" >> "$HOME/.codex/config.toml"
python3 -c "import sys; sys.path.insert(0, '.'); from pathlib import Path; from hub import workspace; \
print('global instructions:', workspace.ensure_global_instructions('$MEMBER', Path('$WS')))"
# the index behind find_api and the "already exists" hook, built now over everything the
# lab brought (shared skills and experiments, methods, hub tools), and shown to work
python3 -c "import sys; sys.path.insert(0, '.'); from hub import apis; n = len(apis.build(rebuild=True)); print('API index:', n, 'entries')"
python3 -c "import sys, json; sys.path.insert(0, '.'); from hub import apis; r = apis.search('move the arm and grasp an object'); \
hits = r.get('results', r) if isinstance(r, dict) else r; print('find_api sample:', [h.get('name') for h in hits[:3]])" || echo "  (find_api sample failed; the index is still there)"
echo "  (Codex will ask once to trust $WS/.codex/hooks.json: say yes, or the lab's hooks stay off)"
echo "  (start the remote-control daemon from there too, so phone sessions open in it:"
echo "   cd $WS && codex app-server daemon restart)"

echo "== 5. the hub as a service"
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/wetrobo-hub.service" <<EOF
[Unit]
Description=WetRobo hub ($SITE)
[Service]
WorkingDirectory=$HUB
ExecStart=$HOME/miniforge3/envs/robot-test/bin/python3 hub/supervisor.py --with-monitor --interval-s 10
Restart=always
[Install]
WantedBy=default.target
EOF
systemctl --user daemon-reload
sudo loginctl enable-linger "$USER" || true

echo
echo "Done ($SITE, $ROBOT). Next, with the arm and the cameras plugged in:"
echo "  cd $HUB && python3 admin/site/detect_hardware.py --write"
[ "$ROBOT" = so101 ] && echo "  start the bench's SO-101 API (its own repository); set home_deg/rest_deg in site/arms/arm1.json from its recorded poses"
echo "  systemctl --user enable --now wetrobo-hub          # monitor: http://localhost:8090"
echo "  cd $WS && codex -m gpt-6-astra                      # starts with the lab's knowledge; accept the hooks once"
echo "Then bring the arm up with a person watching (docs/DEPLOY.md, 'A new bench')."
