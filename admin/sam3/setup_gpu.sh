#!/bin/bash
# Prepare a GPU machine to serve SAM 3 to the WetRobo hub. Run once, as yourself.
#
# Needs: an NVIDIA GPU with ~8 GB, Python 3.10+, git, and a Hugging Face account
# that has been granted access to facebook/sam3 (request it on the model page;
# approval is per person). Nothing here needs sudo.
set -euo pipefail
ENV=${SAM3_ENV:-$HOME/wetrobo-sam3-env}
SRC=${SAM3_SRC:-$HOME/wetrobo-sam3-src}

python3 -m venv "$ENV"
"$ENV/bin/pip" install -q --upgrade pip
"$ENV/bin/pip" install -q torch torchvision pyzmq opencv-python-headless pillow huggingface_hub
[ -d "$SRC" ] || git clone -q https://github.com/facebookresearch/sam3.git "$SRC"
"$ENV/bin/pip" install -q -e "$SRC"

echo "== checking access to the SAM 3 weights"
if ! "$ENV/bin/python" - <<'PY'
from huggingface_hub import HfApi
try:
    HfApi().model_info("facebook/sam3")
except Exception as exc:
    print("NO ACCESS:", exc)
    raise SystemExit(1)
print("access ok")
PY
then
    echo
    echo "You do not have access to the SAM 3 weights yet:"
    echo "  1. request access at https://huggingface.co/facebook/sam3"
    echo "  2. once approved: $ENV/bin/huggingface-cli login"
    echo "  3. run this script again"
    exit 1
fi
"$ENV/bin/python" -c "import torch; print('GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NONE — SAM 3 will be very slow')"
echo
echo "ready. Serve with:  $ENV/bin/python sam3_server.py --endpoint tcp://0.0.0.0:5562"
