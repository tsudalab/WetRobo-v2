#!/bin/bash
#SBATCH --job-name=wetrobo-sam3
#SBATCH --gres=gpu:1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --output=wetrobo-sam3-%j.out
# Submitted by the hub (hub/textseg.py) with the member's own account. Sets up SAM 3
# in their cluster home the first time, then serves it until the job's time runs out.
set -euo pipefail
cd "$HOME/wetrobo"
[ -x "$HOME/wetrobo-sam3-env/bin/python" ] || bash setup_gpu.sh
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("",0)); print(s.getsockname()[1])')
echo "$(hostname) $PORT" > "$HOME/wetrobo/sam3.endpoint"
exec "$HOME/wetrobo-sam3-env/bin/python" sam3_server.py --endpoint "tcp://0.0.0.0:$PORT"
