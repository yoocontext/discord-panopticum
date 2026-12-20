#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [[ $# == 0 ]]; then
  cache=$(mktemp -d)
  trap 'rm -f "$cache/60.npz" "$cache/80.npz"; rmdir "$cache"' EXIT
else
  cache=$1
fi
./run.sh --cache "$cache/60.npz" | diff -u results.json -
./run.sh --control --cache "$cache/80.npz" | diff -u control.json -
./run.sh --repeat --cache "$cache" | diff -u repeat.json -
