#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python3 -m venv "$work/env"
source "$work/env/bin/activate"
python -m pip install -e '.[dev]'
python -m pytest -q
