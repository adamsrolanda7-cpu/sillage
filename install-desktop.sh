#!/usr/bin/env bash
# Installe SILLAGE sur le bureau (Garuda/KDE, XFCE, GNOME, etc.) :
#   - copie l'application dans ~/.local/share/sillage-app ;
#   - crée l'icône « SILLAGE » sur le Bureau et dans le menu applications ;
#   - prépare l'environnement Python (.venv) et les dépendances.
#
# Usage : ./install-desktop.sh [--no-deps] [--uninstall]
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/sillage-app"
APPS_DIR="$DATA_HOME/applications"
ICONS_DIR="$DATA_HOME/icons/hicolor/scalable/apps"
ICON_PATH="$ICONS_DIR/sillage.svg"
DESKTOP_FILE_NAME="SILLAGE.desktop"

SKIP_DEPS=0
UNINSTALL=0

usage() {
  cat <<'EOF'
Usage : ./install-desktop.sh [options]

Installe SILLAGE dans ~/.local/share/sillage-app, crée l'icône « SILLAGE »
sur le bureau et dans le menu applications, et prépare les dépendances Python.

Options :
  --no-deps     Ne pas installer les dépendances Python maintenant
                (elles seront installées au premier clic sur l'icône)
  --uninstall   Supprime les icônes et l'application installée
                (le journal et les réglages locaux sont conservés)
  -h, --help    Affiche cette aide
EOF
}

for arg in "$@"; do
  case "$arg" in
    --no-deps) SKIP_DEPS=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Option inconnue : $arg" >&2; usage >&2; exit 2 ;;
  esac
done

detect_desktop_dir() {
  if [ -n "${SILLAGE_DESKTOP_DIR:-}" ]; then
    printf '%s\n' "$SILLAGE_DESKTOP_DIR"
    return
  fi
  if command -v xdg-user-dir >/dev/null 2>&1; then
    local d
    d="$(xdg-user-dir DESKTOP 2>/dev/null || true)"
    if [ -n "$d" ] && [ "$d" != "$HOME" ]; then
      printf '%s\n' "$d"
      return
    fi
  fi
  printf '%s\n' "$HOME/Desktop"
}

DESKTOP_DIR="$(detect_desktop_dir)"

refresh_caches() {
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
  fi
  for tool in kbuildsycoca6 kbuildsycoca5; do
    if command -v "$tool" >/dev/null 2>&1; then
      if command -v timeout >/dev/null 2>&1; then
        timeout 12 "$tool" --noincremental >/dev/null 2>&1 || true
      else
        "$tool" --noincremental >/dev/null 2>&1 || true
      fi
      break
    fi
  done
}

if [ "$UNINSTALL" = "1" ]; then
  rm -f "$DESKTOP_DIR/$DESKTOP_FILE_NAME" \
        "$APPS_DIR/sillage.desktop" \
        "$APPS_DIR/sillage-stop.desktop" \
        "$ICON_PATH"
  rm -rf "$APP_DIR"
  refresh_caches
  echo "[SILLAGE] Icônes et application supprimées."
  echo "  Le journal et les réglages locaux restent dans : ${SILLAGE_DATA_DIR:-$HOME/.local/share/sillage}"
  exit 0
fi

# 1) Copie de l'application (on conserve .venv pour éviter de tout réinstaller).
mkdir -p "$APP_DIR" "$APPS_DIR" "$ICONS_DIR" "$DESKTOP_DIR"
if [ "$SRC_DIR" != "$APP_DIR" ]; then
  find "$APP_DIR" -mindepth 1 -maxdepth 1 ! -name .venv -exec rm -rf {} +
  tar -C "$SRC_DIR" \
    --exclude=.git --exclude=.venv --exclude=__pycache__ --exclude='*.pyc' \
    --exclude=.pytest_cache --exclude=.coverage --exclude=.env --exclude=state.json \
    --exclude='*.live.json' \
    -cf - . | tar -C "$APP_DIR" -xf -
fi
chmod +x "$APP_DIR/run.sh" "$APP_DIR/setup-env.sh" "$APP_DIR/install-desktop.sh" \
         "$APP_DIR/desktop/sillage-launch.sh" "$APP_DIR/desktop/sillage-stop.sh" 2>/dev/null || true

# 2) Icône.
cp -f "$APP_DIR/sillage/static/img/logo.svg" "$ICON_PATH"

# 3) Raccourcis .desktop (bureau + menu applications).
desktop_quote() {
  local value="$1"
  value="$(printf '%s' "$value" | sed -e 's/[\\"`$]/\\&/g' -e 's/%/%%/g')"
  printf '"%s"' "$value"
}

LAUNCH_EXEC="$(desktop_quote "$APP_DIR/desktop/sillage-launch.sh")"
STOP_EXEC="$(desktop_quote "$APP_DIR/desktop/sillage-stop.sh")"

write_desktop_entry() {
  local path="$1" name="$2" comment="$3" exec_line="$4" icon="$5"
  cat > "$path" <<EOF
[Desktop Entry]
Type=Application
Version=1.0
Name=$name
Comment=$comment
Exec=$exec_line
Icon=$icon
Terminal=false
StartupNotify=false
Categories=Finance;Office;
EOF
  chmod +x "$path"
}

write_desktop_entry "$APPS_DIR/sillage.desktop" \
  "SILLAGE — Trading Desk" \
  "Analyse TradingView, backtest et simulation papier EUR/USD H1" \
  "$LAUNCH_EXEC" "$ICON_PATH"
cp -f "$APPS_DIR/sillage.desktop" "$DESKTOP_DIR/$DESKTOP_FILE_NAME"
chmod +x "$DESKTOP_DIR/$DESKTOP_FILE_NAME"

write_desktop_entry "$APPS_DIR/sillage-stop.desktop" \
  "SILLAGE — Arrêter" \
  "Arrête le serveur SILLAGE lancé par le raccourci" \
  "$STOP_EXEC" "$ICON_PATH"

# KDE / GNOME : marque le raccourci du bureau comme fiable quand l'API existe.
if command -v gio >/dev/null 2>&1; then
  gio set "$DESKTOP_DIR/$DESKTOP_FILE_NAME" metadata::trusted true >/dev/null 2>&1 || true
fi
if command -v touch >/dev/null 2>&1; then
  touch "$DESKTOP_DIR/$DESKTOP_FILE_NAME" 2>/dev/null || true
fi
refresh_caches

# 4) Dépendances Python (le premier clic peut aussi les installer si besoin).
if [ "$SKIP_DEPS" = "0" ]; then
  echo "[SILLAGE] Préparation de l'environnement Python (connexion Internet requise la première fois)..."
  if ! bash "$APP_DIR/setup-env.sh"; then
    echo "[SILLAGE] Avertissement : les dépendances n'ont pas pu être installées maintenant." >&2
    echo "  Le premier clic sur l'icône SILLAGE réessaiera automatiquement." >&2
  fi
fi

echo
echo "[SILLAGE] Installation terminée."
echo "  Application : $APP_DIR"
echo "  Bureau      : $DESKTOP_DIR/$DESKTOP_FILE_NAME"
echo "  Menu        : SILLAGE — Trading Desk / SILLAGE — Arrêter"
echo
echo "Double-clique sur l'icône « SILLAGE » du bureau : FireDragon s'ouvre sur http://127.0.0.1:8080/"
echo "Si KDE demande si tu fais confiance au fichier : clique sur « Continuer » / « Autoriser »."
echo "Pour arrêter : menu applications → « SILLAGE — Arrêter »."
echo "Désinstallation : bash \"$APP_DIR/install-desktop.sh\" --uninstall"
echo "Journal et réglages : ${SILLAGE_DATA_DIR:-$HOME/.local/share/sillage}"
