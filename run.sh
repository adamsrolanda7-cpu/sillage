#!/usr/bin/env bash
# Lance SILLAGE en local (http://127.0.0.1:7891 par défaut).
# Usage : ./run.sh [--no-browser] [--port 7891]
set -euo pipefail

cd "$(dirname "$0")"

# Charge les variables d'environnement locales si un fichier .env existe.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

if [ -x ".venv/bin/python" ]; then
  PYTHON=".venv/bin/python"
else
  PYTHON="${PYTHON:-python3}"
fi

exec "$PYTHON" -m sillage "$@"
