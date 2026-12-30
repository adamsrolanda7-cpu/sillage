#!/usr/bin/env python3
"""Pont local SILLAGE <-> MetaTrader 5 (Exness).

À exécuter sur la machine Windows où le terminal Exness MT5 est ouvert et
connecté. Le pont écoute uniquement sur 127.0.0.1, exige un jeton partagé et
expose une petite API JSON appelée par SILLAGE (mode « réel »).

Endpoints (tous protégés par l'en-tête X-Sillage-Token) :
  GET  /health                 état du pont et du terminal MT5
  GET  /account?symbol=...     solde, équité, valeur du pip, type de compte
  GET  /quote?symbol=...       bid / ask courants
  GET  /positions?symbol=...   positions ouvertes
  POST /order                  envoi d'un ordre marché avec SL / TP
  POST /close                  clôture d'une position par ticket

Mode démonstration sans MT5 (Linux / macOS / Windows) :
  python3 bridge/mt5_bridge.py --simulate --token dev-token
Le broker simulé applique les mêmes contrôles de volume et de stops ; aucun
ordre réel n'est envoyé. Pratique pour tester le parcours « réel » en sécurité.

Le paquet MetaTrader5 n'existe que sous Windows (Python 3.8+).
"""
from __future__ import annotations

import argparse
import hmac
import json
import os
import secrets
import sys
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

VERSION = "1.0.0"
SERVICE = "sillage-mt5-bridge"
MAX_BODY_BYTES = 32 * 1024


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class BrokerError(Exception):
    """Erreur métier renvoyée proprement au client SILLAGE."""


# ---------------------------------------------------------------------------
# Broker MetaTrader 5 réel (Windows)
# ---------------------------------------------------------------------------

class MT5Broker:
    def __init__(self, default_symbol: str = "EURUSDm") -> None:
        try:
            import MetaTrader5 as mt5  # type: ignore
        except Exception as exc:  # pragma: no cover - dépend de Windows
            raise BrokerError(
                "Le paquet Python « MetaTrader5 » est introuvable. "
                "Installe-le avec : pip install MetaTrader5 (Windows uniquement)."
            ) from exc
        self.mt5 = mt5
        self.default_symbol = default_symbol
        self._lock = threading.RLock()
        self._initialized = False
        self._last_error = ""

    # -- initialisation -----------------------------------------------------
    def _ensure(self) -> bool:
        with self._lock:
            mt5 = self.mt5
            if not self._initialized:
                if not mt5.initialize():
                    self._last_error = (
                        f"mt5.initialize() a échoué ({mt5.last_error()}). "
                        "Vérifie que le terminal Exness MT5 est ouvert et connecté."
                    )
                    return False
                self._initialized = True
            terminal = mt5.terminal_info()
            if terminal is None:
                self._last_error = "Terminal MT5 indisponible."
                return False
            if not getattr(terminal, "connected", False):
                self._last_error = "Terminal MT5 ouvert mais non connecté au serveur Exness."
                return False
            return True

    def health(self) -> dict[str, Any]:
        with self._lock:
            ok = self._ensure()
            terminal = self.mt5.terminal_info() if ok else None
            return {
                "mt5_connected": bool(ok),
                "message": "" if ok else (self._last_error or "MT5 non connecté."),
                "terminal": {
                    "company": getattr(terminal, "company", None) if terminal else None,
                    "name": getattr(terminal, "name", None) if terminal else None,
                    "path": getattr(terminal, "path", None) if terminal else None,
                    "trade_allowed": bool(getattr(terminal, "trade_allowed", False)) if terminal else False,
                },
            }

    # -- utilitaires symboles ----------------------------------------------
    def _symbol_info(self, symbol: str):
        mt5 = self.mt5
        info = mt5.symbol_info(symbol)
        if info is None:
            if not mt5.symbol_select(symbol, True):
                raise BrokerError(
                    f"Symbole « {symbol} » introuvable dans Market Watch. "
                    "Ajoute-le dans MT5 (clic droit > Afficher tous les symboles) puis réessaie."
                )
            info = mt5.symbol_info(symbol)
        if info is None:
            raise BrokerError(f"Symbole « {symbol} » indisponible dans MT5.")
        return info

    def _metrics(self, symbol: str) -> dict[str, Any]:
        info = self._symbol_info(symbol)
        point = float(info.point)
        digits = int(info.digits)
        if digits in (3, 5):
            pip_size = point * 10.0
        elif digits == 4:
            pip_size = point
        else:
            pip_size = point * 10.0 if digits > 2 else point
        tick_value = float(getattr(info, "trade_tick_value", 0.0) or 0.0)
        tick_size = float(getattr(info, "trade_tick_size", 0.0) or 0.0) or point
        pip_value = None
        if tick_value > 0 and tick_size > 0:
            pip_value = tick_value * (pip_size / tick_size)
        return {
            "symbol": info.name,
            "digits": digits,
            "point": point,
            "pip_size": pip_size,
            "contract_size": float(info.trade_contract_size),
            "pip_value_per_lot": pip_value,
            "min_lot": float(info.volume_min),
            "max_lot": float(info.volume_max),
            "lot_step": float(info.volume_step),
            "stops_level_points": int(getattr(info, "trade_stops_level", 0) or 0),
            "spread_points": int(getattr(info, "spread", 0) or 0),
        }

    def _filling_mode(self, info) -> int:
        mt5 = self.mt5
        flags = int(getattr(info, "filling_mode", 0) or 0)
        if flags & 1:  # SYMBOL_FILLING_FOK
            return mt5.ORDER_FILLING_FOK
        if flags & 2:  # SYMBOL_FILLING_IOC
            return mt5.ORDER_FILLING_IOC
        return mt5.ORDER_FILLING_RETURN

    # -- compte / cotation --------------------------------------------------
    def account(self, symbol: str) -> dict[str, Any]:
        with self._lock:
            if not self._ensure():
                raise BrokerError(self._last_error or "MT5 non connecté.")
            mt5 = self.mt5
            ai = mt5.account_info()
            if ai is None:
                raise BrokerError("Impossible de lire les informations du compte MT5.")
            metrics = self._metrics(symbol)
            currency = str(ai.currency)
            # Certains comptes Exness Standard Cent sont libellés en cents (USC) :
            # on normalise en USD pour que SILLAGE raisonne en dollars.
            factor = 100.0 if currency.upper() in {"USC", "USX", "USDC", "CENT"} else 1.0
            pip_value = metrics["pip_value_per_lot"]
            return {
                "login": int(ai.login),
                "server": str(ai.server),
                "currency": currency,
                "normalized_currency": "USD",
                "balance": round(float(ai.balance) / factor, 4),
                "equity": round(float(ai.equity) / factor, 4),
                "margin": round(float(ai.margin) / factor, 4),
                "free_margin": round(float(ai.margin_free) / factor, 4),
                "leverage": int(ai.leverage),
                "trade_mode": str(getattr(ai, "trade_mode", "")),
                "is_demo": bool(getattr(ai, "trade_mode", 0) == getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0)),
                "symbol": symbol,
                "pip_value_per_lot": round(pip_value / factor, 6) if pip_value is not None else None,
                "contract_size": metrics["contract_size"],
                "min_lot": metrics["min_lot"],
                "lot_step": metrics["lot_step"],
            }

    def quote(self, symbol: str) -> dict[str, Any]:
        with self._lock:
            if not self._ensure():
                raise BrokerError(self._last_error or "MT5 non connecté.")
            metrics = self._metrics(symbol)
            tick = self.mt5.symbol_info_tick(symbol)
            if tick is None:
                raise BrokerError(f"Aucune cotation disponible pour {symbol}.")
            bid, ask = float(tick.bid), float(tick.ask)
            if bid <= 0 or ask <= 0:
                raise BrokerError(f"Cotation invalide pour {symbol} (marché fermé ?).")
            return {
                "symbol": symbol,
                "bid": bid,
                "ask": ask,
                "spread_pips": round((ask - bid) / metrics["pip_size"], 2),
                "time": datetime.fromtimestamp(int(tick.time), tz=timezone.utc).isoformat(timespec="seconds"),
            }

    def positions(self, symbol: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if not self._ensure():
                raise BrokerError(self._last_error or "MT5 non connecté.")
            mt5 = self.mt5
            raw = mt5.positions_get(symbol=symbol) if symbol else mt5.positions_get()
            if raw is None:
                return []
            out = []
            for p in raw:
                out.append({
                    "ticket": int(p.ticket),
                    "symbol": str(p.symbol),
                    "side": "BUY" if int(p.type) == mt5.POSITION_TYPE_BUY else "SELL",
                    "volume": float(p.volume),
                    "price_open": float(p.price_open),
                    "price_current": float(p.price_current),
                    "sl": float(p.sl),
                    "tp": float(p.tp),
                    "profit": round(float(p.profit), 4),
                    "time": datetime.fromtimestamp(int(p.time), tz=timezone.utc).isoformat(timespec="seconds"),
                })
            return out

    # -- ordres -------------------------------------------------------------
    def order(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if not self._ensure():
                raise BrokerError(self._last_error or "MT5 non connecté.")
            mt5 = self.mt5
            symbol = str(payload.get("symbol") or self.default_symbol).strip()
            side = str(payload.get("side") or "").upper()
            if side not in ("BUY", "SELL"):
                raise BrokerError("Champ « side » invalide : BUY ou SELL attendu.")
            try:
                volume = round(float(payload.get("volume") or 0), 2)
                sl = float(payload.get("sl") or 0.0)
                tp = float(payload.get("tp") or 0.0)
                deviation = int(payload.get("deviation") or 20)
            except (TypeError, ValueError) as exc:
                raise BrokerError("Paramètres d'ordre invalides.") from exc
            info = self._symbol_info(symbol)
            metrics = self._metrics(symbol)
            if volume <= 0:
                raise BrokerError("Volume nul ou négatif.")
            if volume < metrics["min_lot"] - 1e-9:
                raise BrokerError(f"Volume {volume} inférieur au minimum ({metrics['min_lot']}).")
            if volume > metrics["max_lot"] + 1e-9:
                raise BrokerError(f"Volume {volume} supérieur au maximum ({metrics['max_lot']}).")
            step = metrics["lot_step"] or 0.01
            if abs(volume / step - round(volume / step)) > 1e-6:
                raise BrokerError(f"Volume {volume} hors du pas de lot ({step}).")
            tick = mt5.symbol_info_tick(symbol)
            if tick is None:
                raise BrokerError(f"Aucune cotation pour {symbol}.")
            price = float(tick.ask) if side == "BUY" else float(tick.bid)
            if price <= 0:
                raise BrokerError(f"Cotation invalide pour {symbol}.")
            min_dist = metrics["stops_level_points"] * metrics["point"]
            if sl > 0:
                if side == "BUY" and sl >= price - min_dist:
                    raise BrokerError("Stop loss trop proche ou au-dessus du prix pour un achat.")
                if side == "SELL" and sl <= price + min_dist:
                    raise BrokerError("Stop loss trop proche ou sous le prix pour une vente.")
            if tp > 0:
                if side == "BUY" and tp <= price + min_dist:
                    raise BrokerError("Take profit trop proche ou sous le prix pour un achat.")
                if side == "SELL" and tp >= price - min_dist:
                    raise BrokerError("Take profit trop proche ou au-dessus du prix pour une vente.")
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "symbol": symbol,
                "volume": volume,
                "type": mt5.ORDER_TYPE_BUY if side == "BUY" else mt5.ORDER_TYPE_SELL,
                "price": price,
                "sl": sl,
                "tp": tp,
                "deviation": max(1, min(deviation, 200)),
                "magic": 726001,
                "comment": str(payload.get("comment") or "SILLAGE")[:26],
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": self._filling_mode(info),
            }
            result = mt5.order_send(request)
            if result is None:
                raise BrokerError(f"order_send a échoué ({mt5.last_error()}).")
            if int(result.retcode) != int(mt5.TRADE_RETCODE_DONE):
                raise BrokerError(f"MT5 a refusé l'ordre : code {result.retcode} ({result.comment}).")
            return {
                "ticket": int(result.order),
                "price": float(result.price),
                "volume": float(result.volume),
                "retcode": int(result.retcode),
                "comment": str(result.comment),
            }

    def close(self, ticket: int) -> dict[str, Any]:
        with self._lock:
            if not self._ensure():
                raise BrokerError(self._last_error or "MT5 non connecté.")
            mt5 = self.mt5
            try:
                ticket = int(ticket)
            except (TypeError, ValueError) as exc:
                raise BrokerError("Ticket invalide.") from exc
            found = mt5.positions_get(ticket=ticket)
            if not found:
                raise BrokerError(f"Position {ticket} introuvable dans MT5 (déjà clôturée ?).")
            pos = found[0]
            symbol = str(pos.symbol)
            info = self._symbol_info(symbol)
            metrics = self._metrics(symbol)
            tick = mt5.symbol_info_tick(symbol)
            if tick is None:
                raise BrokerError(f"Aucune cotation pour {symbol}.")
            is_buy = int(pos.type) == int(mt5.POSITION_TYPE_BUY)
            price = float(tick.bid) if is_buy else float(tick.ask)
            request = {
                "action": mt5.TRADE_ACTION_DEAL,
                "position": ticket,
                "symbol": symbol,
                "volume": float(pos.volume),
                "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
                "price": price,
                "deviation": 20,
                "magic": 726001,
                "comment": "SILLAGE close",
                "type_time": mt5.ORDER_TIME_GTC,
                "type_filling": self._filling_mode(info),
            }
            result = mt5.order_send(request)
            if result is None:
                raise BrokerError(f"order_send a échoué ({mt5.last_error()}).")
            if int(result.retcode) != int(mt5.TRADE_RETCODE_DONE):
                raise BrokerError(f"Clôture refusée par MT5 : code {result.retcode} ({result.comment}).")
            factor = 100.0 if str(getattr(mt5.account_info(), "currency", "USD")).upper() in {"USC", "USX", "USDC", "CENT"} else 1.0
            return {
                "ticket": ticket,
                "close_price": float(result.price),
                "volume": float(pos.volume),
                "profit": round(float(pos.profit) / factor, 4),
            }


# ---------------------------------------------------------------------------
# Broker simulé (sans MT5)
# ---------------------------------------------------------------------------

class SimBroker:
    """Broker en mémoire pour tester le parcours « réel » sans risque."""

    def __init__(self, default_symbol: str = "EURUSDm", balance: float = 20.0, price: float = 1.07) -> None:
        self.default_symbol = default_symbol
        self.balance = float(balance)
        self.price = float(price)
        self.contract_size = 1000.0
        self.pip_value = 0.10
        self._open_positions: dict[int, dict[str, Any]] = {}
        self.next_ticket = 100001
        self._lock = threading.RLock()

    def _quote_values(self) -> tuple[float, float]:
        bid = round(self.price, 5)
        ask = round(self.price + 0.00012, 5)  # 1,2 pip de spread
        return bid, ask

    def health(self) -> dict[str, Any]:
        return {
            "mt5_connected": True,
            "message": "",
            "terminal": {"company": "SILLAGE Simulate", "name": "simulate", "path": None, "trade_allowed": True},
        }

    def account(self, symbol: str) -> dict[str, Any]:
        with self._lock:
            floating = sum(self._position_profit(p) for p in self._open_positions.values())
            return {
                "login": 999000, "server": "Sillage-Simulate", "currency": "USD",
                "normalized_currency": "USD", "balance": round(self.balance, 4),
                "equity": round(self.balance + floating, 4), "margin": 0.0,
                "free_margin": round(self.balance, 4), "leverage": 500, "trade_mode": "simulate",
                "is_demo": True, "symbol": symbol, "pip_value_per_lot": self.pip_value,
                "contract_size": self.contract_size, "min_lot": 0.01, "lot_step": 0.01,
            }

    def quote(self, symbol: str) -> dict[str, Any]:
        bid, ask = self._quote_values()
        return {"symbol": symbol, "bid": bid, "ask": ask,
                "spread_pips": round((ask - bid) / 0.0001, 2), "time": _now_iso()}

    def _position_profit(self, pos: dict[str, Any]) -> float:
        bid, ask = self._quote_values()
        if pos["side"] == "BUY":
            current = bid
            diff = current - pos["price_open"]
        else:
            current = ask
            diff = pos["price_open"] - current
        return diff * pos["volume"] * self.contract_size

    def positions(self, symbol: str | None = None) -> list[dict[str, Any]]:
        with self._lock:
            out = []
            for p in self._open_positions.values():
                if symbol and p["symbol"] != symbol:
                    continue
                item = dict(p)
                item["profit"] = round(self._position_profit(p), 4)
                out.append(item)
            return out

    def order(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            symbol = str(payload.get("symbol") or self.default_symbol).strip()
            side = str(payload.get("side") or "").upper()
            if side not in ("BUY", "SELL"):
                raise BrokerError("Champ « side » invalide : BUY ou SELL attendu.")
            try:
                volume = round(float(payload.get("volume") or 0), 2)
                sl = float(payload.get("sl") or 0.0)
                tp = float(payload.get("tp") or 0.0)
            except (TypeError, ValueError) as exc:
                raise BrokerError("Paramètres d'ordre invalides.") from exc
            if volume < 0.01 or volume > 200:
                raise BrokerError("Volume hors limites (0,01 à 200 lots).")
            if abs(round(volume / 0.01) - volume / 0.01) > 1e-6:
                raise BrokerError("Volume hors du pas de lot 0,01.")
            bid, ask = self._quote_values()
            price = ask if side == "BUY" else bid
            if sl > 0:
                if side == "BUY" and sl >= price:
                    raise BrokerError("Stop loss au-dessus du prix pour un achat.")
                if side == "SELL" and sl <= price:
                    raise BrokerError("Stop loss sous le prix pour une vente.")
            if tp > 0:
                if side == "BUY" and tp <= price:
                    raise BrokerError("Take profit sous le prix pour un achat.")
                if side == "SELL" and tp >= price:
                    raise BrokerError("Take profit au-dessus du prix pour une vente.")
            ticket = self.next_ticket
            self.next_ticket += 1
            self._open_positions[ticket] = {
                "ticket": ticket, "symbol": symbol, "side": side, "volume": volume,
                "price_open": price, "price_current": price, "sl": sl, "tp": tp,
                "profit": 0.0, "time": _now_iso(),
            }
            return {"ticket": ticket, "price": price, "volume": volume, "retcode": 10009,
                    "comment": "simulated"}

    def close(self, ticket: int) -> dict[str, Any]:
        with self._lock:
            try:
                ticket = int(ticket)
            except (TypeError, ValueError) as exc:
                raise BrokerError("Ticket invalide.") from exc
            pos = self._open_positions.get(ticket)
            if not pos:
                raise BrokerError(f"Position {ticket} introuvable (déjà clôturée ?).")
            bid, ask = self._quote_values()
            close_price = bid if pos["side"] == "BUY" else ask
            profit = self._position_profit(pos)
            self.balance = round(self.balance + profit, 4)
            del self._open_positions[ticket]
            return {"ticket": ticket, "close_price": close_price, "volume": pos["volume"],
                    "profit": round(profit, 4)}


# ---------------------------------------------------------------------------
# Serveur HTTP local
# ---------------------------------------------------------------------------

class BridgeHandler(BaseHTTPRequestHandler):
    server_version = f"SillageBridge/{VERSION}"
    protocol_version = "HTTP/1.1"
    broker: Any = None
    token: str = ""
    mode: str = "mt5"

    # -- log discret --------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        ts = datetime.now().strftime("%H:%M:%S")
        sys.stderr.write(f"[{ts}] {fmt % args}\n")

    # -- réponses -----------------------------------------------------------
    def _send(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _authorized(self) -> bool:
        supplied = self.headers.get("X-Sillage-Token") or ""
        if not supplied:
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                supplied = auth[7:].strip()
        if not supplied:
            return False
        return hmac.compare_digest(supplied.encode("utf-8"), self.token.encode("utf-8"))

    def _discard_body(self) -> None:
        """Vide le corps d'une requête refusée pour préserver les connexions keep-alive."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            return
        try:
            self.rfile.read(length)
        except Exception:
            self.close_connection = True

    def _json_body(self) -> dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length > MAX_BODY_BYTES:
            self.close_connection = True
            raise BrokerError("Requête trop volumineuse.")
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
        except Exception as exc:
            raise BrokerError("Corps JSON invalide.") from exc
        if not isinstance(data, dict):
            raise BrokerError("Un objet JSON est attendu.")
        return data

    def _query(self) -> dict[str, str]:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        return {k: v[0] for k, v in qs.items() if v}

    def _symbol(self, query: dict[str, str]) -> str:
        symbol = query.get("symbol") or getattr(self.broker, "default_symbol", "EURUSDm")
        return str(symbol).strip()[:20]

    # -- routage ------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        if not self._authorized():
            self._send(401, {"ok": False, "error": "Jeton SILLAGE manquant ou invalide."})
            return
        path = urlparse(self.path).path.rstrip("/") or "/"
        query = self._query()
        try:
            if path == "/health":
                payload = {"ok": True, "service": SERVICE, "version": VERSION, "mode": self.mode,
                           "server_time": _now_iso()}
                payload.update(self.broker.health())
                self._send(200, payload)
            elif path == "/account":
                self._send(200, {"ok": True, "account": self.broker.account(self._symbol(query))})
            elif path == "/quote":
                self._send(200, {"ok": True, **self.broker.quote(self._symbol(query))})
            elif path == "/positions":
                symbol = query.get("symbol")
                self._send(200, {"ok": True,
                                 "positions": self.broker.positions(str(symbol).strip() if symbol else None)})
            else:
                self._send(404, {"ok": False, "error": "Route inconnue."})
        except BrokerError as exc:
            self._send(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # pragma: no cover - filet de sécurité
            self._send(500, {"ok": False, "error": f"Erreur interne du pont : {type(exc).__name__}: {exc}"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._authorized():
            self._discard_body()
            self._send(401, {"ok": False, "error": "Jeton SILLAGE manquant ou invalide."})
            return
        path = urlparse(self.path).path.rstrip("/") or "/"
        try:
            payload = self._json_body()
            if path == "/order":
                result = self.broker.order(payload)
                self._send(200, {"ok": True, **result})
            elif path == "/close":
                if "ticket" not in payload:
                    raise BrokerError("Champ « ticket » manquant.")
                result = self.broker.close(payload["ticket"])
                self._send(200, {"ok": True, **result})
            else:
                self._send(404, {"ok": False, "error": "Route inconnue."})
        except BrokerError as exc:
            self._send(400, {"ok": False, "error": str(exc)})
        except Exception as exc:  # pragma: no cover - filet de sécurité
            self._send(500, {"ok": False, "error": f"Erreur interne du pont : {type(exc).__name__}: {exc}"})


def make_server(host: str, port: int, broker: Any, token: str, mode: str = "mt5") -> ThreadingHTTPServer:
    handler = type("ConfiguredBridgeHandler", (BridgeHandler,), {"broker": broker, "token": token, "mode": mode})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="Pont local SILLAGE <-> MetaTrader 5 (Exness)")
    parser.add_argument("--host", default="127.0.0.1", help="Adresse d'écoute (127.0.0.1 par défaut)")
    parser.add_argument("--port", type=int, default=8787, help="Port d'écoute (8787 par défaut)")
    parser.add_argument("--token", default=os.environ.get("SILLAGE_BRIDGE_TOKEN", ""),
                        help="Jeton partagé (ou variable SILLAGE_BRIDGE_TOKEN)")
    parser.add_argument("--symbol", default="EURUSDm", help="Symbole par défaut (EURUSDm)")
    parser.add_argument("--simulate", action="store_true", help="Broker simulé, sans MetaTrader 5")
    parser.add_argument("--sim-balance", type=float, default=20.0, help="Solde simulé (USD)")
    parser.add_argument("--sim-price", type=float, default=1.07, help="Prix simulé EUR/USD")
    parser.add_argument("--allow-remote", action="store_true",
                        help="Autoriser une écoute non locale (déconseillé)")
    args = parser.parse_args()

    if args.host not in ("127.0.0.1", "localhost", "::1") and not args.allow_remote:
        print("Refus : le pont doit écouter sur 127.0.0.1. Utilise --allow-remote pour outrepasser.", file=sys.stderr)
        sys.exit(2)

    token = args.token.strip() or secrets.token_urlsafe(24)
    try:
        broker = SimBroker(args.symbol, args.sim_balance, args.sim_price) if args.simulate else MT5Broker(args.symbol)
    except BrokerError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        sys.exit(1)
    mode = "simulate" if args.simulate else "mt5"
    try:
        server = make_server(args.host, args.port, broker, token, mode)
    except OSError as exc:
        print(f"Impossible d'écouter sur {args.host}:{args.port} : {exc}", file=sys.stderr)
        sys.exit(1)

    print("=" * 64)
    print("  SILLAGE — Pont local MetaTrader 5")
    print(f"  Mode        : {'SIMULATION (aucun ordre réel)' if args.simulate else 'MT5 réel (Windows)'}")
    print(f"  Écoute      : http://{args.host}:{args.port}")
    print(f"  Jeton       : {token}")
    print("  À saisir dans SILLAGE > Exécution : URL du pont + jeton ci-dessus.")
    print("  Laisse cette fenêtre ouverte. Ctrl+C pour arrêter.")
    print("=" * 64)
    sys.stdout.flush()
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        print("\nArrêt du pont SILLAGE.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
