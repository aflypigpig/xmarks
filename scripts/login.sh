#!/usr/bin/env bash
set -eu

cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.."
export XMARKS_HOME="${XMARKS_HOME:-$PWD}"
exec .venv/bin/python login.py "$@"
