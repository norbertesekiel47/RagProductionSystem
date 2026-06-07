#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"

if [ ! -f "$ROOT/.env" ]; then
  cp "$ROOT/.env.example" "$ROOT/.env"
  echo "Created .env from .env.example"
fi

if [ ! -d "$ROOT/backend/.venv" ]; then
  /opt/homebrew/bin/python3.12 -m venv "$ROOT/backend/.venv"
  echo "Created backend venv"
fi

"$ROOT/backend/.venv/bin/pip" install -q -r "$ROOT/backend/requirements.txt"
echo "Installed backend requirements"

if [ ! -d "$ROOT/frontend/node_modules" ]; then
  cd "$ROOT/frontend" && npm install
  echo "Installed frontend deps"
fi
