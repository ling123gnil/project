#!/usr/bin/env bash
set -euo pipefail
python -m scripts.init_db
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8006}" --reload
