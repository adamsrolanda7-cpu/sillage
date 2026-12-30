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

SYSTEM_PYTHON="${PYTHON:-python3}"

explain_venv_error() {
  echo "[SILLAGE] Impossible de créer l'environnement Python .venv." >&2
  echo "  - Garuda / Arch : sudo pacman -S python" >&2
  echo "  - Debian / Ubuntu : sudo apt install python3-venv" >&2
  echo "  Puis relance : ./run.sh" >&2
}

if [ ! -x ".venv/bin/python" ]; then
  echo "[SILLAGE] Première utilisation : création de l'environnement Python (.venv)..."
  if ! command -v "$SYSTEM_PYTHON" >/dev/null 2>&1; then
    echo "[SILLAGE] Python 3 est introuvable. Installe-le : sudo pacman -S python" >&2
    exit 1
  fi
  if ! "$SYSTEM_PYTHON" -m venv .venv; then
    rm -rf .venv
    explain_venv_error
    exit 1
  fi
fi

# N'installe les dépendances qu'une fois par version de requirements.txt.
if ! command -v sha256sum >/dev/null 2>&1; then
  echo "[SILLAGE] sha256sum est introuvable (paquet coreutils)." >&2
  exit 1
fi
REQ_HASH="$(sha256sum requirements.txt | cut -d' ' -f1)"
REQ_MARKER=".venv/.sillage-req-${REQ_HASH}"

if [ ! -f "$REQ_MARKER" ]; then
  if ! .venv/bin/python -m pip --version >/dev/null 2>&1; then
    echo "[SILLAGE] pip manque dans .venv : recréation de l'environnement..."
    rm -rf .venv
    if ! "$SYSTEM_PYTHON" -m venv .venv; then
      rm -rf .venv
      explain_venv_error
      exit 1
    fi
  fi
  echo "[SILLAGE] Installation des dépendances (première fois, connexion Internet requise)..."
  if ! .venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt; then
    echo "[SILLAGE] Échec de l'installation des dépendances." >&2
    echo "[SILLAGE] Vérifie ta connexion Internet puis relance : ./run.sh" >&2
    exit 1
  fi
  touch "$REQ_MARKER"
fi

exec .venv/bin/python -m sillage "$@"
