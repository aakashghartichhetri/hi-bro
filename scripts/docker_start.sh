#!/bin/sh
set -eu
export IFMS_REQUIRE_LIVE=1 IFMS_AUTO_REFRESH=0 IFMS_DIRECTORY_ONLY=0
python scripts/seed_live.py --data-dir "$IFMS_DATA_DIR"
exec uvicorn ifms.app:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
