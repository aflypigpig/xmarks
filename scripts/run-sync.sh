#!/usr/bin/env bash
set -eu

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export XMARKS_HOME="${XMARKS_HOME:-$PWD}"
mkdir -p logs
log_file=logs/sync.log

if [[ -f "$log_file" ]] && (( $(wc -c < "$log_file") > 2097152 )); then
    mv -f "$log_file" "$log_file.1"
fi

timestamp() {
    TZ=Asia/Shanghai date '+%Y-%m-%dT%H:%M:%S%z'
}

status=0
{
    printf '[%s] xMarks start\n' "$(timestamp)"
    .venv/bin/python sync.py "$@" || status=$?
    printf '[%s] xMarks exit=%s\n' "$(timestamp)" "$status"
} >> "$log_file" 2>&1
exit "$status"
