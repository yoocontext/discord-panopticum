#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# == 0 ]]; then
  cache=$(mktemp -d)
  trap 'rm -f "$cache/100.npz" "$cache/120.npz"; rmdir "$cache"' EXIT
else
  cache=$1
fi
./run.sh --cache "$cache/100.npz" | diff -u results.json -
./run.sh --control --cache "$cache/120.npz" | diff -u control.json -
