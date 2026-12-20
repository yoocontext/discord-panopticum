#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
./run.sh --verify
cache=$(mktemp -d)
trap 'rm -f "$cache/v.npz"; rmdir "$cache"' EXIT
./run.sh --cache "$cache/v.npz" | diff -u results.json -
