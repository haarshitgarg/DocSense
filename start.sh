#!/usr/bin/env bash
# Start DocSense: ChromaDB (Docker) + FastAPI backend
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BACKEND_DIR="$SCRIPT_DIR/backend"
VENV="$BACKEND_DIR/.venv"

# --- ChromaDB ---
echo "[docsense] starting ChromaDB..."
docker compose -f "$SCRIPT_DIR/docker-compose.yml" up -d
echo "[docsense] ChromaDB ready on :8001"

# --- Python venv ---
if [ ! -d "$VENV" ]; then
  echo "[docsense] creating Python venv..."
  python3 -m venv "$VENV"
  "$VENV/bin/pip" install -q -r "$BACKEND_DIR/requirements.txt"
  echo "[docsense] dependencies installed"
fi

# --- Backend ---
echo "[docsense] starting backend on :8000..."
cd "$BACKEND_DIR"
exec "$VENV/bin/uvicorn" app.main:app \
  --host 0.0.0.0 \
  --port 8000 \
  --env-file .env \
  --log-level info
