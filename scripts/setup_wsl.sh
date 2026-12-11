#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# All environments stay inside WSL; nothing is installed into system Python.
python3 -m venv "$HOME/.venvs/photo3d-cpu"
"$HOME/.venvs/photo3d-cpu/bin/python" -m pip install --no-compile -r requirements-wsl.lock.txt --extra-index-url https://download.pytorch.org/whl/cpu
"$HOME/.venvs/photo3d-cpu/bin/python" scripts/setup_assets.py

if [[ ! -d vendor/3d-photo-inpainting ]]; then
    git clone https://github.com/vt-vl-lab/3d-photo-inpainting.git vendor/3d-photo-inpainting
    git -C vendor/3d-photo-inpainting checkout de0446740a3726f3de76c32e78b43bd985d987f9
fi
if [[ "$(git -C vendor/3d-photo-inpainting rev-parse HEAD)" != de0446740a3726f3de76c32e78b43bd985d987f9 ]]; then
    echo 'Inpainting repository revision mismatch; inspect the checkout before continuing.' >&2
    exit 1
fi
python3 -m venv "$HOME/.venvs/photo3d-inpaint"
"$HOME/.venvs/photo3d-inpaint/bin/python" -m pip install --no-compile -r requirements-inpainting.lock.txt --extra-index-url https://download.pytorch.org/whl/cpu
# --allow-mirror permits the documented third-party mirror if the official host fails.
"$HOME/.venvs/photo3d-inpaint/bin/python" scripts/prepare_inpainting.py "$@"
"$HOME/.venvs/photo3d-cpu/bin/python" scripts/run_depth.py assets/demo.png --output outputs/demo
echo 'Ready. Run: ~/.venvs/photo3d-cpu/bin/python -m photo3d.server'
