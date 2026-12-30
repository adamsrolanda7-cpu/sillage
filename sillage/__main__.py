"""Lancement local de SILLAGE : python3 -m sillage"""
from __future__ import annotations

import argparse
import sys
import threading
import time
import webbrowser

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="sillage",
        description="SILLAGE — Trading Desk local (EUR/USD H1, Exness Standard Cent, capital 20 $)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (127.0.0.1 par défaut)")
    parser.add_argument("--port", type=int, default=7891, help="Port local (7891 par défaut)")
    parser.add_argument("--no-browser", action="store_true", help="Ne pas ouvrir le navigateur")
    parser.add_argument("--allow-remote", action="store_true",
                        help="Autoriser une écoute réseau (déconseillé : aucune authentification)")
    args = parser.parse_args()

    if args.host not in LOOPBACK_HOSTS and not args.allow_remote:
        print("Refus : SILLAGE doit rester local (127.0.0.1). Utilise --allow-remote pour outrepasser.", file=sys.stderr)
        sys.exit(2)

    try:
        import uvicorn
    except Exception:
        print("Dépendances manquantes. Lance : pip install -r requirements.txt", file=sys.stderr)
        sys.exit(1)

    url = f"http://{'127.0.0.1' if args.host in ('localhost', '::1') else args.host}:{args.port}"
    print("=" * 62)
    print("  SILLAGE — Trading Desk")
    print("  EUR/USD · H1 · Exness Standard Cent · capital 20 $")
    print(f"  Interface : {url}")
    print("  Mode par défaut : simulation papier (aucun ordre réel).")
    print("  Ctrl+C pour arrêter.")
    print("=" * 62)
    sys.stdout.flush()

    if not args.no_browser:
        def _open() -> None:
            time.sleep(0.9)
            try:
                webbrowser.open(url)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run("sillage.app:app", host=args.host, port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
