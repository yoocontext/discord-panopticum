#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
./run.sh --verify
if [[ $# == 0 ]]; then
  cache=$(mktemp -d)
  trap 'rm -f "$cache"/{140,160,extra140,extra160}.npz; rmdir "$cache"' EXIT
else
  cache=$1
fi
./run.sh --cache "$cache" | diff -u results.json -
./run.sh --control --cache "$cache" | diff -u control.json -
