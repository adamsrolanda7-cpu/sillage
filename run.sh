#!/usr/bin/env bash
# Lance SILLAGE en local (http://127.0.0.1:8080 par défaut).
# Usage : ./run.sh [--no-browser] [--port 8080] [--lan]
#   --lan : accessible depuis le téléphone sur le même Wi-Fi (même port, sans mot de passe).
#
# Au premier lancement, crée automatiquement .venv et installe les dépendances
# (connexion Internet requise une seule fois). Les lancements suivants sont hors ligne.
set -euo pipefail

cd "$(dirname "$0")"

# Charge les variables d'environnement locales si un fichier .env existe.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

bash ./setup-env.sh

exec .venv/bin/python -m sillage "$@"
