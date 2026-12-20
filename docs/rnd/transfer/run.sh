#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/../stability:$PWD/../signals:$PWD/../quality:$PWD/../expansion:$PWD/../recurrence:$PWD/../participation:$PWD/../geometry:$PWD/../nuclei:$PWD/../themes:$PWD/../coherence:$PWD/../archive:$PWD:$PWD/../benchmark:$PWD/../dialogues:$PWD/../constellations:$PWD/../adaptive:$PWD/../timeline"
export TZ=UTC HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 NUMBA_NUM_THREADS=1
py=$(uv run --offline --no-project --python 3.14 --with-requirements ../timeline/requirements.txt python -c 'import sys; print(sys.executable)')
export PATH="/Applications/pgAdmin 4.app/Contents/SharedSupport:$PATH"
exec "$py" -B learn.py "$@"
