#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# == 0 ]]; then
  cache=$(mktemp -d)
  trap 'rm -f "$cache/full.npz" "$cache"/mask*.npz; rmdir "$cache"' EXIT
else
  cache=$1
fi
./run.sh --cache "$cache" | diff -u results.json -
