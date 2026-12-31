#!/usr/bin/env bash
# Lance SILLAGE en arrière-plan (si besoin) puis ouvre l'interface dans le navigateur.
# Appelé par l'icône « SILLAGE » du bureau et du menu applications.
set -uo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${SILLAGE_DESKTOP_PORT:-8080}"
URL="http://127.0.0.1:${PORT}"
DATA_DIR="${SILLAGE_DATA_DIR:-$HOME/.local/share/sillage}"
LOG_FILE="$DATA_DIR/launcher.log"
PID_FILE="$DATA_DIR/server.pid"
mkdir -p "$DATA_DIR"

notify() {
  if command -v notify-send >/dev/null 2>&1; then
    notify-send -a SILLAGE "$1" "${2:-}" >/dev/null 2>&1 || true
  fi
}

show_error() {
  if command -v kdialog >/dev/null 2>&1; then
    kdialog --title "SILLAGE" --error "$1" >/dev/null 2>&1 || true
  elif command -v zenity >/dev/null 2>&1; then
    zenity --error --title="SILLAGE" --text="$1" >/dev/null 2>&1 || true
  else
    notify "SILLAGE" "$1"
  fi
}

health_ok() {
  local body=""
  if command -v curl >/dev/null 2>&1; then
    body=$(curl -fsS --max-time 2 "$URL/api/health" 2>/dev/null) || return 1
  elif command -v python3 >/dev/null 2>&1; then
    body=$(python3 - "$URL/api/health" <<'PY' 2>/dev/null
import sys
import urllib.request

try:
    with urllib.request.urlopen(sys.argv[1], timeout=2) as response:
        sys.stdout.write(response.read().decode("utf-8", "replace"))
except Exception:
    sys.exit(1)
PY
    ) || return 1
  else
    return 1
  fi
  if printf '%s' "$body" | grep -Eq '"name"[[:space:]]*:[[:space:]]*"SILLAGE"'; then
    return 0
  fi
  return 1
}

open_browser() {
  local target="${URL}/"
  if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "$target" >/dev/null 2>&1 && return 0
  fi
  for browser in firedragon firefox chromium google-chrome; do
    if command -v "$browser" >/dev/null 2>&1; then
      nohup "$browser" "$target" >/dev/null 2>&1 &
      return 0
    fi
  done
  if command -v gio >/dev/null 2>&1; then
    gio open "$target" >/dev/null 2>&1 && return 0
  fi
  return 1
}

# Déjà lancé (par l'icône ou par ./run.sh sur le même port) : ouvrir directement.
if health_ok; then
  open_browser || true
  exit 0
fi

notify "SILLAGE" "Démarrage de SILLAGE…"
rm -f "$PID_FILE"
setsid bash -c 'echo $$ > "$1"; shift; exec bash "$@"' _ "$PID_FILE" \
  "$APP_DIR/run.sh" --no-browser --port "$PORT" >>"$LOG_FILE" 2>&1 </dev/null &
sleep 0.3

READY=0
for _ in $(seq 1 240); do
  if health_ok; then
    READY=1
    break
  fi
  if [ -s "$PID_FILE" ]; then
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; then
      sleep 0.3
      if health_ok; then
        READY=1
      fi
      break
    fi
  fi
  sleep 1
done

if [ "$READY" = "1" ]; then
  open_browser || show_error "SILLAGE est lancé sur ${URL}/ — ouvre cette adresse dans FireDragon."
  notify "SILLAGE" "Prêt : ${URL}/"
  exit 0
fi

show_error "SILLAGE n'a pas pu démarrer. Détails dans : ${LOG_FILE}"
exit 1
