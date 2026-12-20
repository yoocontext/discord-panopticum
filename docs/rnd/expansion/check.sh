#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
./run.sh --verify
if [[ $# == 0 ]]; then
  cache=$(mktemp -d)
  trap 'rm -f "$cache/full.npz"; rmdir "$cache"' EXIT
else
  cache=$1
fi
./run.sh --cache "$cache/full.npz" | diff -u results.json -
