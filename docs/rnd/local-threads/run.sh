#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/Applications/pgAdmin 4.app/Contents/SharedSupport:$PATH"
export TZ=UTC PYTHONPATH="$PWD/../threads:$PWD/../benchmark:$PWD/../dialogues"
python3 -B experiment.py "$@"
