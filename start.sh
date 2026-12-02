#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    "${PYTHON_BIN:-python3.13}" -m venv .venv
fi
if ! .venv/bin/python -c 'import fastapi, uvicorn, httpx, openpyxl, pyproj, shapefile, numpy, tzdata' >/dev/null 2>&1 || ! cmp -s requirements.txt .venv/ifms-runtime-requirements.txt; then
    .venv/bin/python -m pip install -r requirements.txt
    cp requirements.txt .venv/ifms-runtime-requirements.txt
fi
.venv/bin/python -m pip check
DATA_DIR=${IFMS_DATA_DIR:-"$PWD/live-data"}
.venv/bin/python scripts/seed_live.py --data-dir "$DATA_DIR"
exec .venv/bin/python scripts/launch.py live --existing-only --data-dir "$DATA_DIR" "$@"
