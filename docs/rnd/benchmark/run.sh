#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="$PWD/../dialogues"
export PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=4
export TZ=UTC LC_ALL=C
pgadmin="/Applications/pgAdmin 4.app/Contents/SharedSupport"
if [[ -x "$pgadmin/pg_restore" ]]; then
    export PATH="$pgadmin:$PATH"
fi
work=$(mktemp -d /tmp/dialogue-bench.XXXXXXXX)
cleanup() {
    if [[ -f "$work/data/postmaster.pid" ]]; then
        pg_ctl -D "$work/data" -m fast -w stop >&2 || return 1
    fi
    rm -rf "$work"
}
trap cleanup EXIT
initdb -D "$work/data" --no-locale --encoding=UTF8 --auth-local=trust --auth-host=reject > "$work/init.log"
pg_ctl -D "$work/data" -o "-h '' -k $work" -l "$work/server.log" -w start >&2
if [[ -n "${PYTHON:-}" ]]; then
    interpreter="$PYTHON"
else
    interpreter=$(uv run --no-project --python 3.14 --with-requirements requirements.txt \
        python -c 'import sys; print(sys.executable)')
fi
"$interpreter" -B bench.py --socket "$work" "$@" > "$work/results.json"
if [[ -f results.json ]]; then
    python3 -B compare.py "$work/results.json" >&2
fi
cat "$work/results.json"
