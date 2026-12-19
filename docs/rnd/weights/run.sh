#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/../dialogues:$PWD/../noise:$PWD/../benchmark"
export HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
uv run --no-project --python 3.14 --with-requirements ../benchmark/requirements.txt python -B experiment.py
