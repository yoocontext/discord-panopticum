#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
./run.sh --verify
cache=$(mktemp -d)
trap 'rm -f "$cache/windows.npz"; rmdir "$cache"' EXIT
./run.sh --cache "$cache/windows.npz" | diff -u results.json -
