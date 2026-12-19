#!/bin/bash
# Keep optional models separate from the default Google-only checks.
set -euo pipefail
cd "$(dirname "$0")"
for area in adaptive weights timeline; do
    echo "$area"
    "./$area/run.sh" | diff -u "$area/results.json" -
done
if [[ -n "${E5_DIR:-}" ]]; then
    echo models
    ./models/run.sh --model "$E5_DIR" | diff -u models/results.json -
else
    echo "Skipping E5 (set E5_DIR to an absolute path)"
fi
if [[ "${CHECK_LOCAL_THREADS:-0}" == 1 ]]; then
    echo local-threads
    ./local-threads/run.sh --numeric | diff -u local-threads/numeric.json -
    ./local-threads/run.sh | diff -u local-threads/results.json -
else
    echo "Skipping local LLM (see local-threads/README.md)"
fi
