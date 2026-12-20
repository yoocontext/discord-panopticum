#!/bin/bash
# Confirm the saved research results without overwriting them.
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/Applications/pgAdmin 4.app/Contents/SharedSupport:$PATH"
export TZ=UTC PYTHONPATH="$PWD/dialogues:$PWD/benchmark"
for area in threads noise; do
    echo "$area"
    python3 -B "$area/evaluate.py" | diff -u "$area/results.json" -
done
for area in utterances constellations; do
    echo "$area"
    "./$area/run.sh" | diff -u "$area/results.json" -
done
