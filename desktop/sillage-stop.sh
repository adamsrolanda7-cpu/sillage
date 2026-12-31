#!/usr/bin/env bash
# Arrête l'instance SILLAGE lancée par l'icône du bureau.
set -uo pipefail

DATA_DIR="${SILLAGE_DATA_DIR:-$HOME/.local/share/sillage}"
PID_FILE="$DATA_DIR/server.pid"

notify() {
  if command -v notify-send >/dev/null 2>&1; then
    notify-send -a SILLAGE "$1" "${2:-}" >/dev/null 2>&1 || true
  fi
}

if [ ! -s "$PID_FILE" ]; then
  notify "SILLAGE" "Aucune instance lancée par le raccourci n'est active."
  exit 0
fi

pid="$(cat "$PID_FILE" 2>/dev/null || true)"
if [ -z "$pid" ] || ! kill -0 "$pid" 2>/dev/null; then
  rm -f "$PID_FILE"
  notify "SILLAGE" "SILLAGE n'est déjà plus lancé."
  exit 0
fi

cmd="$(ps -p "$pid" -o args= 2>/dev/null || true)"
case "$cmd" in
  *sillage*) ;;
  *)
    notify "SILLAGE" "Le processus ${pid} n'est pas SILLAGE ; arrêt annulé."
    exit 1
    ;;
esac

kill "$pid" 2>/dev/null || true
for _ in $(seq 1 30); do
  if ! kill -0 "$pid" 2>/dev/null; then
    break
  fi
  sleep 0.1
done
if kill -0 "$pid" 2>/dev/null; then
  kill -9 "$pid" 2>/dev/null || true
fi
rm -f "$PID_FILE"
notify "SILLAGE" "SILLAGE est arrêté."
exit 0
