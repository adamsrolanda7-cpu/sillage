"""Lancement local de SILLAGE : python3 -m sillage"""
from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
import webbrowser

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
DEFAULT_PORT = 8080


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sillage",
        description="SILLAGE — Trading Desk local (EUR/USD H1, Exness Standard Cent, capital 20 $)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (127.0.0.1 par défaut)")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Port local ({DEFAULT_PORT} par défaut)")
    parser.add_argument(
        "--lan",
        action="store_true",
        help="Autoriser l'accès depuis le réseau local (téléphone sur le même Wi-Fi) — sans authentification",
    )
    parser.add_argument("--no-browser", action="store_true", help="Ne pas ouvrir le navigateur")
    parser.add_argument(
        "--allow-remote",
        action="store_true",
        help="Autoriser une écoute réseau (déconseillé : aucune authentification)",
    )
    return parser


def apply_lan(args: argparse.Namespace) -> None:
    """--lan équivaut à --host 0.0.0.0 --allow-remote (sauf hôte déjà explicite)."""
    if args.lan:
        args.allow_remote = True
        if args.host in LOOPBACK_HOSTS:
            args.host = "0.0.0.0"


def lan_addresses() -> list[str]:
    """Adresses IPv4 non loopback de la machine, pour l'accès téléphone."""
    ips: list[str] = []

    def add(ip: str) -> None:
        if ip and not ip.startswith("127.") and ":" not in ip and ip not in ips:
            ips.append(ip)

    # Adresse de l'interface utilisée pour sortir (aucun paquet n'est envoyé en UDP).
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("192.0.2.1", 80))  # TEST-NET-1
            add(sock.getsockname()[0])
        finally:
            sock.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(str(info[4][0]))
    except OSError:
        pass
    return ips


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    apply_lan(args)

    if args.host not in LOOPBACK_HOSTS and not args.allow_remote:
        print("Refus : SILLAGE doit rester local (127.0.0.1). Utilise --lan ou --allow-remote pour outrepasser.", file=sys.stderr)
        sys.exit(2)

    try:
        import uvicorn
    except Exception:
        print("Dépendances manquantes. Lance : ./run.sh (ou pip install -r requirements.txt)", file=sys.stderr)
        sys.exit(1)

    remote = args.host not in LOOPBACK_HOSTS
    if args.host in ("0.0.0.0", "::"):
        local_url = f"http://127.0.0.1:{args.port}"
        lan_urls = [f"http://{ip}:{args.port}" for ip in lan_addresses()]
    else:
        local_url = f"http://{args.host}:{args.port}"
        lan_urls = []

    print("=" * 62)
    print("  SILLAGE — Trading Desk")
    print("  EUR/USD · H1 · Exness Standard Cent · capital 20 $")
    print(f"  Interface : {local_url}")
    if remote:
        if lan_urls:
            print("  Téléphone / autre appareil (même Wi-Fi) :")
            for url in lan_urls:
                print(f"    {url}")
        else:
            print("  Aucune adresse réseau détectée : vérifie la connexion Wi-Fi/Ethernet.")
        print("  Attention : accès réseau autorisé SANS mot de passe — réseau privé uniquement.")
    print("  Mode par défaut : simulation papier (aucun ordre réel).")
    print("  Ctrl+C pour arrêter.")
    print("=" * 62)
    sys.stdout.flush()

    if not args.no_browser:
        def _open() -> None:
            time.sleep(0.9)
            try:
                webbrowser.open(local_url)
            except Exception:
                pass
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run("sillage.app:app", host=args.host, port=args.port, log_level="warning", access_log=False)


if __name__ == "__main__":
    main()
