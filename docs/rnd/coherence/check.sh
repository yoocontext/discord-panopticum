#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
./run.sh | diff -u results.json -
./run.sh --holdout | diff -u holdout.json -
