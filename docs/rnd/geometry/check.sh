#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# == 0 ]]; then
  ./run.sh | diff -u dev.json -
  ./run.sh --fresh | diff -u fresh.json -
else
  ./run.sh --cache "$1/dev.npz" | diff -u dev.json -
  ./run.sh --cache "$1/fresh.npz" --fresh | diff -u fresh.json -
fi
