#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/../constellations:$PWD/../dialogues:$PWD/../benchmark"
export TZ=UTC HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python_bin=$(uv run --no-project --python 3.14 --with-requirements ../constellations/requirements.txt python -c 'import sys; print(sys.executable)')
export PATH="/Applications/pgAdmin 4.app/Contents/SharedSupport:$PATH"
"$python_bin" -B compare_models.py "$@"
