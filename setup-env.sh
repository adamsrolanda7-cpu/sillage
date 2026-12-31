#!/usr/bin/env bash
# Prépare l'environnement Python isolé .venv et installe les dépendances
# (une seule fois par version de requirements.txt).
# Utilisé par run.sh et install-desktop.sh.
set -euo pipefail

cd "$(dirname "$0")"

# Charge les variables d'environnement locales si un fichier .env existe.
if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

VENV_DIR=".venv"
VENV_PY="$VENV_DIR/bin/python"
SYSTEM_PYTHON="${PYTHON:-python3}"

explain_venv_error() {
  echo "[SILLAGE] Impossible de préparer l'environnement Python .venv." >&2
  echo "  - Garuda / Arch : sudo pacman -S python python-pip" >&2
  echo "  - Debian / Ubuntu : sudo apt install python3-venv python3-pip" >&2
  echo "  Puis relance : ./run.sh" >&2
}

create_venv() {
  if "$SYSTEM_PYTHON" -m venv "$VENV_DIR" >/dev/null 2>&1; then
    return 0
  fi
  rm -rf "$VENV_DIR"
  echo "[SILLAGE] venv avec pip intégré indisponible : création d'un environnement sans pip..."
  if "$SYSTEM_PYTHON" -m venv --without-pip "$VENV_DIR" >/dev/null 2>&1; then
    return 0
  fi
  rm -rf "$VENV_DIR"
  return 1
}

if [ ! -x "$VENV_PY" ]; then
  echo "[SILLAGE] Première utilisation : création de l'environnement Python (.venv)..."
  if ! command -v "$SYSTEM_PYTHON" >/dev/null 2>&1; then
    echo "[SILLAGE] Python 3 est introuvable. Installe-le : sudo pacman -S python" >&2
    exit 1
  fi
  if ! create_venv; then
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
REQ_MARKER="$VENV_DIR/.sillage-req-${REQ_HASH}"

pip_local_ok() {
  "$VENV_PY" -m pip --version >/dev/null 2>&1
}

system_pip_with_python() {
  "$SYSTEM_PYTHON" -m pip --version >/dev/null 2>&1 || return 1
  "$SYSTEM_PYTHON" -m pip --help 2>/dev/null | grep -q -- '--python'
}

bootstrap_pip() {
  if pip_local_ok; then
    return 0
  fi
  # Pip système récent : installe pip dans le .venv sans rien toucher au système.
  if system_pip_with_python; then
    echo "[SILLAGE] Installation de pip dans .venv..."
    if "$SYSTEM_PYTHON" -m pip --python "$VENV_PY" install --disable-pip-version-check --quiet pip >/dev/null 2>&1 \
      && pip_local_ok; then
      return 0
    fi
  fi
  # Dernier recours : script officiel get-pip.py dans le .venv.
  if command -v curl >/dev/null 2>&1 || command -v wget >/dev/null 2>&1; then
    echo "[SILLAGE] Installation de pip dans .venv..."
    local tmp
    tmp="$(mktemp -d 2>/dev/null || printf '%s' '.pip-bootstrap')"
    mkdir -p "$tmp"
    if command -v curl >/dev/null 2>&1; then
      curl -fsSL --max-time 60 -o "$tmp/get-pip.py" https://bootstrap.pypa.io/get-pip.py 2>/dev/null || true
    else
      wget -q -T 60 -O "$tmp/get-pip.py" https://bootstrap.pypa.io/get-pip.py 2>/dev/null || true
    fi
    if [ -s "$tmp/get-pip.py" ] \
      && "$VENV_PY" "$tmp/get-pip.py" --disable-pip-version-check --no-warn-script-location >/dev/null 2>&1 \
      && pip_local_ok; then
      rm -rf "$tmp"
      return 0
    fi
    rm -rf "$tmp"
  fi
  return 1
}

if [ ! -f "$REQ_MARKER" ]; then
  if ! bootstrap_pip; then
    echo "[SILLAGE] pip est introuvable dans .venv et n'a pas pu être installé." >&2
    explain_venv_error
    exit 1
  fi
  echo "[SILLAGE] Installation des dépendances (première fois, connexion Internet requise)..."
  if ! "$VENV_PY" -m pip install --disable-pip-version-check -r requirements.txt; then
    echo "[SILLAGE] Échec de l'installation des dépendances." >&2
    echo "[SILLAGE] Vérifie ta connexion Internet puis relance : ./run.sh" >&2
    exit 1
  fi
  touch "$REQ_MARKER"
fi
