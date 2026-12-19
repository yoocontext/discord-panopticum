#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# == 0 ]]; then
  ./run.sh | diff -u results.json -
  ./run.sh --holdout | diff -u holdout.json -
else
  ./run.sh --cache "$1/dev.npz" | diff -u results.json -
  ./run.sh --cache "$1/test.npz" --holdout | diff -u holdout.json -
fi
