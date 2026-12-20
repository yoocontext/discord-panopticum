#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/../dialogues:$PWD/../benchmark"
export TZ=UTC LC_ALL=C PYTHONDONTWRITEBYTECODE=1
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4
interpreter=$(uv run --no-project --python 3.14 --with-requirements ../benchmark/requirements.txt \
    python -c 'import sys; print(sys.executable)')
export PATH="/Applications/pgAdmin 4.app/Contents/SharedSupport:$PATH"
"$interpreter" -B experiment.py
