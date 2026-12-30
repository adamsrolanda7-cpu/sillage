"""Exécution des plans : simulation papier locale + pont MT5 réel.

Règles de sécurité :
- simulation (papier) : risk gate complet, hors session toléré avec avertissement ;
- réel : confirmation forte (phrase EXECUTER), session ouverte, tous les contrôles
  au vert, pont MT5 joignable, compte de type Standard Cent vérifié, prix proche
  du plan. Tout échec bloque l'ordre.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from typing import Any

import httpx

from . import storage
from .market_data import get_market_service
from .strategy import (
    DEFAULT_CONFIG, StrategyConfig, check_risk, session_status,
)

CONFIRM_PHRASE = "EXECUTER"
MODE_PAPER = "paper"
MODE_LIVE = "live"
LOOPBACK_URL_RE = re.compile(r"^http://(127\.0\.0\.1|localhost)(:\d{1,5})?/?$")
SYMBOL_RE = re.compile(r"^[A-Za-z0-9._#-]{2,20}$")


class ExecutionError(Exception):
    """Erreur d'exécution destinée à l'API (message clair en français)."""

    def __init__(self, message: str, status_code: int = 400, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class BridgeError(Exception):
    pass


# ---------------------------------------------------------------------------
# Utilitaires
# ---------------------------------------------------------------------------

def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _market_price() -> float | None:
    try:
        snap = get_market_service().snapshot()
        price = snap.get("price")
        return float(price) if price else None
    except Exception:
        return None


def _event(state: dict[str, Any], kind: str, message: str, payload: dict[str, Any] | None = None) -> None:
    events = state.setdefault("events", [])
    events.append({"time": storage.now_iso(), "kind": kind, "message": message, "payload": payload or {}})
    state["events"] = events[-300:]


def _ensure_day(bucket: dict[str, Any], now: datetime, balance: float) -> dict[str, Any]:
    today = now.astimezone(timezone.utc).date().isoformat()
    day = bucket.get("day") or {}
    if day.get("date") != today:
        day = {"date": today, "start_balance": round(float(balance), 4)}
        bucket["day"] = day
    return day


def _position_size_guard(size: dict[str, Any]) -> str:
    return str(size.get("reason") or "Taille de position indisponible.")


# ---------------------------------------------------------------------------
# Simulation papier
# ---------------------------------------------------------------------------

def _paper_daily(paper: dict[str, Any], now: datetime) -> dict[str, Any]:
    today = now.astimezone(timezone.utc).date().isoformat()
    day = _ensure_day(paper, now, float(paper["balance"]))
    closed_today = [t for t in paper["trades"] if t.get("closed_at", "")[:10] == today]
    opened_today = [p for p in paper["positions"] if p.get("opened_at", "")[:10] == today]
    opened_today_closed = [t for t in closed_today if t.get("opened_at", "")[:10] == today]
    realized_today = sum(float(t.get("pnl_usd", 0.0)) for t in closed_today)
    losses_today = sum(1 for t in closed_today if float(t.get("pnl_usd", 0.0)) < 0)
    start_balance = float(day.get("start_balance", paper["balance"]))
    pnl_pct = (realized_today / start_balance * 100.0) if start_balance else 0.0
    return {
        "date": day["date"],
        "start_balance": round(start_balance, 4),
        "realized_pnl_usd": round(realized_today, 4),
        "pnl_pct": round(pnl_pct, 3),
        "trades_today": len(opened_today) + len(opened_today_closed),
        "losses_today": losses_today,
        "closed_trades_today": len(closed_today),
    }


def _enrich_position(pos: dict[str, Any], price: float | None, cfg: StrategyConfig = DEFAULT_CONFIG) -> dict[str, Any]:
    out = dict(pos)
    direction = 1 if pos["side"] == "BUY" else -1
    entry = float(pos["entry"])
    lots = float(pos["lots"])
    mark = float(price) if price is not None else entry
    floating = (mark - entry) * direction * lots * cfg.contract_size
    risk_dist = abs(entry - float(pos["sl"]))
    r_now = ((mark - entry) * direction / risk_dist) if risk_dist > 0 else 0.0
    out.update({
        "mark_price": round(mark, 5),
        "floating_usd": round(floating, 4),
        "floating_r": round(r_now, 2),
        "sl_distance_pips": round(abs(mark - float(pos["sl"])) / cfg.pip_size, 2),
        "tp_distance_pips": round(abs(float(pos["tp"]) - mark) / cfg.pip_size, 2),
    })
    return out


def _close_paper_position(
    state: dict[str, Any], pos: dict[str, Any], exit_price: float, now: datetime,
    reason: str, detail: str = "", cfg: StrategyConfig = DEFAULT_CONFIG,
) -> dict[str, Any]:
    paper = state["paper"]
    direction = 1 if pos["side"] == "BUY" else -1
    entry = float(pos["entry"])
    lots = float(pos["lots"])
    exit_price = round(float(exit_price), 5)
    pnl = (exit_price - entry) * direction * lots * cfg.contract_size
    risk_usd = float(pos.get("risk_usd") or 0.0)
    r_mult = pnl / risk_usd if risk_usd > 0 else 0.0
    prev_balance = float(paper["balance"])
    new_balance = round(prev_balance + pnl, 4)
    paper["balance"] = new_balance
    trade = {
        "ticket": pos["ticket"],
        "mode": MODE_PAPER,
        "symbol": pos.get("symbol", cfg.symbol),
        "side": pos["side"],
        "lots": lots,
        "entry": entry,
        "exit": exit_price,
        "sl": float(pos["sl"]),
        "tp": float(pos["tp"]),
        "opened_at": pos["opened_at"],
        "closed_at": _iso(now),
        "pnl_usd": round(pnl, 4),
        "pnl_pct": round(pnl / prev_balance * 100.0, 3) if prev_balance else 0.0,
        "r_multiple": round(r_mult, 3),
        "reason": reason,
        "detail": detail,
        "balance_after": new_balance,
        "plan_id": pos.get("plan_id"),
        "confidence": pos.get("confidence"),
    }
    paper["positions"] = [p for p in paper["positions"] if p["ticket"] != pos["ticket"]]
    paper["trades"].append(trade)
    paper["trades"] = paper["trades"][-400:]
    _event(state, "close", f"{pos['ticket']} clôturé ({reason}) · P&L {pnl:+.2f} $", {
        "ticket": pos["ticket"], "reason": reason, "pnl_usd": trade["pnl_usd"],
    })
    return trade


def _resolve_paper_against_price(
    state: dict[str, Any], price: float | None, now: datetime, cfg: StrategyConfig = DEFAULT_CONFIG,
    context: str = "cours actuel",
) -> list[dict[str, Any]]:
    """Clôture les positions papier dont le SL ou le TP est déjà dépassé."""
    if price is None:
        return []
    paper = state["paper"]
    closed: list[dict[str, Any]] = []
    for pos in list(paper["positions"]):
        direction = 1 if pos["side"] == "BUY" else -1
        sl, tp = float(pos["sl"]), float(pos["tp"])
        hit_reason = None
        hit_price = None
        if direction > 0:
            if price >= tp:
                hit_reason, hit_price = "tp", tp
            elif price <= sl:
                hit_reason, hit_price = "sl", sl
        else:
            if price <= tp:
                hit_reason, hit_price = "tp", tp
            elif price >= sl:
                hit_reason, hit_price = "sl", sl
        if hit_reason:
            detail = ("Cible atteinte" if hit_reason == "tp" else "Stop traversé") + f" ({context} {price:.5f})."
            closed.append(_close_paper_position(state, pos, hit_price, now, hit_reason, detail, cfg))
    return closed


def _sync_state(state: dict[str, Any], now: datetime, cfg: StrategyConfig = DEFAULT_CONFIG) -> dict[str, Any]:
    paper = state["paper"]
    _ensure_day(paper, now, float(paper["balance"]))
    price = _market_price()
    _resolve_paper_against_price(state, price, now, cfg)
    return state


def _execute_paper(
    state: dict[str, Any], plan: dict[str, Any], session: dict[str, Any],
    now: datetime, cfg: StrategyConfig,
) -> dict[str, Any]:
    paper = state["paper"]
    price = _market_price()
    _resolve_paper_against_price(state, price, now, cfg)
    daily = _paper_daily(paper, now)
    risk = check_risk(
        side=plan["side"], entry=float(plan["entry"]), sl=float(plan["sl"]), tp=float(plan["tp"]),
        balance=float(paper["balance"]), cfg=cfg,
        session_open=bool(session["is_open"]),
        open_positions=len(paper["positions"]),
        trades_today=daily["trades_today"],
        losses_today=daily["losses_today"],
        daily_pnl_pct=daily["pnl_pct"],
        spread_pips=cfg.spread_pips,
        allow_outside_session=True,
        confidence=float(plan.get("confidence", 0.0)),
    )
    if risk["decision"] != "approved":
        labels = ", ".join(c["label"] for c in risk["blocking"]) or "contrôle bloquant"
        raise ExecutionError(
            f"Risk gate : exécution refusée ({labels}).",
            409, {"risk": risk, "checks": risk["checks"]},
        )

    ticket = f"P-{int(paper['next_ticket']):06d}"
    paper["next_ticket"] = int(paper["next_ticket"]) + 1
    position = {
        "ticket": ticket,
        "mode": MODE_PAPER,
        "plan_id": plan["id"],
        "symbol": cfg.symbol,
        "side": plan["side"],
        "lots": risk["volume"],
        "entry": round(float(plan["entry"]), 5),
        "sl": round(float(plan["sl"]), 5),
        "tp": round(float(plan["tp"]), 5),
        "sl_pips": risk["sl_pips"],
        "tp_pips": risk["tp_pips"],
        "risk_usd": risk["risk_usd"],
        "risk_pct": risk["risk_pct_actual"],
        "opened_at": _iso(now),
        "confidence": plan.get("confidence"),
        "source": plan.get("source", "vision"),
    }
    paper["positions"].append(position)
    plan["executed"] = True
    plan["executed_at"] = _iso(now)
    plan["executed_mode"] = MODE_PAPER
    plan["ticket"] = ticket
    _event(state, "execute", f"Ordre simulé {ticket} · {plan['side']} {risk['volume']:.2f} lot à {position['entry']:.5f}", {
        "ticket": ticket, "plan_id": plan["id"], "side": plan["side"], "lots": risk["volume"],
    })

    auto_closed: list[dict[str, Any]] = []
    if price is not None:
        auto_closed = _resolve_paper_against_price(state, price, now, cfg, context="cours déjà au-delà du niveau")
    open_position = next((p for p in paper["positions"] if p["ticket"] == ticket), None)

    message = f"Ordre simulé exécuté : {ticket} · {plan['side']} {risk['volume']:.2f} lot à {position['entry']:.5f}."
    if auto_closed:
        tr = auto_closed[0]
        label = "cible (TP)" if tr["reason"] == "tp" else "stop (SL)"
        message += f" Le cours actuel a déjà dépassé la {label} : position clôturée en simulation à {tr['exit']:.5f} ({tr['pnl_usd']:+.2f} $)."
    account = _account_snapshot(state, now, cfg, price)
    return {
        "ok": True,
        "mode": MODE_PAPER,
        "ticket": ticket,
        "position": _enrich_position(open_position, price, cfg) if open_position else None,
        "auto_closed": auto_closed,
        "trade": auto_closed[0] if auto_closed else None,
        "checks": risk["checks"],
        "risk": risk,
        "warnings": [c["detail"] for c in risk["checks"] if c["status"] == "warn"],
        "message": message,
        "account": account,
        "plan": plan,
    }


# ---------------------------------------------------------------------------
# Pont MT5 (mode réel)
# ---------------------------------------------------------------------------

def _bridge_call(
    method: str, path: str, settings: dict[str, Any], payload: dict[str, Any] | None = None,
    timeout: float = 4.0,
) -> dict[str, Any]:
    base = str(settings.get("bridge_url") or "").rstrip("/")
    if not base:
        raise BridgeError("URL du pont MT5 non configurée.")
    if not LOOPBACK_URL_RE.match(base + "/") and not LOOPBACK_URL_RE.match(base):
        raise BridgeError("Le pont doit être une adresse locale (http://127.0.0.1:8787).")
    token = str(settings.get("bridge_token") or "")
    headers = {"Accept": "application/json"}
    if token:
        headers["X-Sillage-Token"] = token
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            resp = client.request(method, base + path, json=payload, headers=headers)
    except Exception as exc:  # pragma: no cover - dépend de l'environnement
        raise BridgeError(f"Pont MT5 injoignable sur {base} ({type(exc).__name__}).") from exc
    if resp.status_code == 401:
        raise BridgeError("Jeton refusé par le pont MT5 (vérifie le token).")
    try:
        data = resp.json()
    except Exception as exc:
        raise BridgeError(f"Réponse illisible du pont MT5 (HTTP {resp.status_code}).") from exc
    if resp.status_code >= 400 or data.get("ok") is False:
        raise BridgeError(str(data.get("error") or f"Le pont MT5 a renvoyé HTTP {resp.status_code}."))
    return data


def _ensure_bridge_settings(settings: dict[str, Any]) -> None:
    if not settings.get("bridge_token"):
        raise ExecutionError("Jeton du pont MT5 manquant : renseigne-le dans l'onglet Exécution.", 400)


def _fetch_live_balance(state: dict[str, Any], settings: dict[str, Any], *, timeout: float = 2.5) -> float | None:
    """Lit le solde réel sur le pont MT5 et le met en cache dans l'état (best effort)."""
    if not settings.get("bridge_token"):
        return None
    symbol = str(settings.get("symbol") or DEFAULT_CONFIG.symbol)
    try:
        data = _bridge_call("GET", f"/account?symbol={symbol}", settings, timeout=timeout)
    except BridgeError:
        return None
    account = data.get("account") or {}
    raw = account.get("balance")
    try:
        balance = round(float(raw), 4) if raw is not None else None
    except (TypeError, ValueError):
        balance = None
    if balance is not None:
        live = state.setdefault("live", {})
        live["balance"] = balance
        live["balance_updated_at"] = _iso(_utc_now())
    return balance


def _cached_live_balance(state: dict[str, Any]) -> float | None:
    raw = state.get("live", {}).get("balance")
    try:
        return round(float(raw), 4) if raw is not None else None
    except (TypeError, ValueError):
        return None


def _live_daily(state: dict[str, Any], now: datetime, balance: float) -> dict[str, Any]:
    live = state["live"]
    today = now.astimezone(timezone.utc).date().isoformat()
    closed_today = [t for t in live.get("trades", []) if t.get("closed_at", "")[:10] == today]
    opened_today = [p for p in live.get("positions", []) if p.get("opened_at", "")[:10] == today]
    realized = sum(float(t.get("pnl_usd", 0.0)) for t in closed_today)
    losses = sum(1 for t in closed_today if float(t.get("pnl_usd", 0.0)) < 0)
    start = float(balance) - realized
    pnl_pct = (realized / start * 100.0) if start else 0.0
    return {
        "trades_today": len(opened_today) + len(closed_today),
        "losses_today": losses,
        "pnl_pct": round(pnl_pct, 3),
        "realized_pnl_usd": round(realized, 4),
    }


def _execute_live(
    state: dict[str, Any], plan: dict[str, Any], session: dict[str, Any],
    now: datetime, cfg: StrategyConfig, *, confirm: bool, phrase: str,
) -> dict[str, Any]:
    if not confirm or str(phrase or "").strip().upper() != CONFIRM_PHRASE:
        raise ExecutionError(
            f"Confirmation forte requise : coche la case et tape {CONFIRM_PHRASE} pour envoyer un ordre réel.",
            428,
        )
    ex = state["execution"]
    _ensure_bridge_settings(ex)
    if not session["is_open"]:
        raise ExecutionError(
            f"Ordre réel bloqué : {session['label']}. Fenêtre autorisée : 07h–17h UTC, vendredi avant 15h UTC.",
            409, {"session": session},
        )
    symbol = str(ex.get("symbol") or cfg.symbol)

    try:
        health = _bridge_call("GET", "/health", ex)
    except BridgeError as exc:
        raise ExecutionError(str(exc), 503) from exc
    if not health.get("mt5_connected"):
        raise ExecutionError(
            "Le pont répond mais le terminal MT5 n'est pas connecté. Ouvre Exness MT5, connecte le compte puis réessaie.",
            503, {"health": health},
        )
    try:
        account = _bridge_call("GET", f"/account?symbol={symbol}", ex).get("account") or {}
        quote = _bridge_call("GET", f"/quote?symbol={symbol}", ex)
        bridge_positions = _bridge_call("GET", f"/positions?symbol={symbol}", ex).get("positions") or []
    except BridgeError as exc:
        raise ExecutionError(str(exc), 502) from exc

    balance = float(account.get("balance") or 0.0)
    if balance <= 0:
        raise ExecutionError("Solde du compte MT5 illisible ou nul : ordre refusé.", 409, {"account": account})
    state["live"]["balance"] = round(balance, 4)
    state["live"]["balance_updated_at"] = _iso(now)
    pip_value = account.get("pip_value_per_lot")
    try:
        pip_value_f = float(pip_value) if pip_value is not None else None
    except (TypeError, ValueError):
        pip_value_f = None
    if pip_value_f is None or not (0.085 <= pip_value_f <= 0.115):
        detected = f"{pip_value_f:.2f} $/pip" if pip_value_f is not None else "inconnue"
        raise ExecutionError(
            "Sécurité compte : ce plan est calibré pour un compte Exness Standard Cent "
            f"(≈ 0,10 $/pip par lot). Valeur détectée : {detected}. Ordre refusé pour éviter un risque démultiplié.",
            409, {"account": account},
        )

    bid, ask = float(quote.get("bid") or 0.0), float(quote.get("ask") or 0.0)
    if bid <= 0 or ask <= 0:
        raise ExecutionError("Cotation du pont MT5 invalide : ordre refusé.", 502, {"quote": quote})
    price_now = ask if plan["side"] == "BUY" else bid
    sl_dist = abs(float(plan["entry"]) - float(plan["sl"]))
    deviation = abs(price_now - float(plan["entry"]))
    if sl_dist > 0 and deviation > 0.5 * sl_dist:
        raise ExecutionError(
            f"Prix actuel ({price_now:.5f}) trop éloigné du plan ({float(plan['entry']):.5f}) : "
            "relance l'analyse sur une capture actuelle avant d'exécuter en réel.",
            409, {"price_now": price_now, "plan_entry": plan["entry"]},
        )

    daily = _live_daily(state, now, balance)
    risk = check_risk(
        side=plan["side"], entry=price_now, sl=float(plan["sl"]), tp=float(plan["tp"]),
        balance=balance, cfg=cfg,
        session_open=bool(session["is_open"]),
        open_positions=len(bridge_positions),
        trades_today=daily["trades_today"],
        losses_today=daily["losses_today"],
        daily_pnl_pct=daily["pnl_pct"],
        spread_pips=max(0.2, (ask - bid) / cfg.pip_size) if ask > bid else cfg.spread_pips,
        allow_outside_session=False,
        confidence=float(plan.get("confidence", 0.0)),
    )
    if risk["decision"] != "approved":
        labels = ", ".join(c["label"] for c in risk["blocking"]) or "contrôle bloquant"
        raise ExecutionError(
            f"Risk gate : ordre réel refusé ({labels}).",
            409, {"risk": risk, "checks": risk["checks"], "account": account, "quote": quote},
        )

    payload = {
        "symbol": symbol,
        "side": plan["side"],
        "volume": risk["volume"],
        "sl": round(float(plan["sl"]), 5),
        "tp": round(float(plan["tp"]), 5),
        "comment": f"SILLAGE {plan['id']}",
        "deviation": 20,
    }
    try:
        order = _bridge_call("POST", "/order", ex, payload)
    except BridgeError as exc:
        raise ExecutionError(f"Ordre refusé par MT5 : {exc}", 502) from exc
    ticket = order.get("ticket")
    if ticket is None:
        raise ExecutionError("MT5 n'a pas renvoyé de ticket : ordre considéré comme non exécuté.", 502, {"order": order})
    ticket_str = f"L-{ticket}"
    fill_price = float(order.get("price") or price_now)
    position = {
        "ticket": ticket_str,
        "mt5_ticket": ticket,
        "mode": MODE_LIVE,
        "plan_id": plan["id"],
        "symbol": symbol,
        "side": plan["side"],
        "lots": risk["volume"],
        "entry": round(fill_price, 5),
        "plan_entry": round(float(plan["entry"]), 5),
        "sl": round(float(plan["sl"]), 5),
        "tp": round(float(plan["tp"]), 5),
        "sl_pips": risk["sl_pips"],
        "tp_pips": risk["tp_pips"],
        "risk_usd": risk["risk_usd"],
        "risk_pct": risk["risk_pct_actual"],
        "opened_at": _iso(now),
        "confidence": plan.get("confidence"),
        "source": plan.get("source", "vision"),
    }
    state["live"]["positions"].append(position)
    plan["executed"] = True
    plan["executed_at"] = _iso(now)
    plan["executed_mode"] = MODE_LIVE
    plan["ticket"] = ticket_str
    _event(state, "execute_live",
           f"Ordre réel {ticket_str} · {plan['side']} {risk['volume']:.2f} lot à {fill_price:.5f}",
           {"ticket": ticket_str, "plan_id": plan["id"], "side": plan["side"], "lots": risk["volume"]})
    return {
        "ok": True,
        "mode": MODE_LIVE,
        "ticket": ticket_str,
        "position": _enrich_position(position, price_now, cfg),
        "checks": risk["checks"],
        "risk": risk,
        "warnings": [c["detail"] for c in risk["checks"] if c["status"] == "warn"],
        "message": f"Ordre réel envoyé à MT5 : {ticket_str} · {plan['side']} {risk['volume']:.2f} lot à {fill_price:.5f}.",
        "account": _account_snapshot(state, now, cfg, price_now, live_balance=balance, live_positions=bridge_positions),
        "plan": plan,
        "order": order,
    }


# ---------------------------------------------------------------------------
# API haut niveau
# ---------------------------------------------------------------------------

def execute_plan(plan_id: str, *, confirm: bool = False, phrase: str = "", now: datetime | None = None) -> dict[str, Any]:
    now = now or _utc_now()
    cfg = DEFAULT_CONFIG

    def _do(state: dict[str, Any]) -> dict[str, Any]:
        plan = state.get("plans", {}).get(plan_id)
        if not plan:
            raise ExecutionError("Plan introuvable ou expiré. Relance l'analyse de la capture.", 404)
        side = str(plan.get("side") or "WAIT").upper()
        if side not in ("BUY", "SELL") or float(plan.get("confidence", 0.0)) < 55 or plan.get("actionable") is False:
            raise ExecutionError(
                "Plan non exécutable : aucun setup validé (attente ou score de confluence inférieur à 55).",
                422, {"plan": plan},
            )
        all_open = state["paper"]["positions"] + state["live"]["positions"]
        if any(p.get("plan_id") == plan_id for p in all_open):
            raise ExecutionError("Ce plan est déjà exécuté : une position est encore ouverte.", 409)
        session = session_status(now=now, cfg=cfg)
        mode = state["execution"].get("mode", MODE_PAPER)
        if mode == MODE_LIVE:
            return _execute_live(state, plan, session, now, cfg, confirm=confirm, phrase=phrase)
        return _execute_paper(state, plan, session, now, cfg)

    return storage.mutate_state(_do)


def _account_snapshot(
    state: dict[str, Any], now: datetime, cfg: StrategyConfig = DEFAULT_CONFIG, price: float | None = None,
    *, live_balance: float | None = None, live_positions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    price = price if price is not None else _market_price()
    mode = state["execution"].get("mode", MODE_PAPER)
    session = session_status(now=now, cfg=cfg)
    paper = state["paper"]
    paper_daily = _paper_daily(paper, now)
    paper_positions = [_enrich_position(p, price, cfg) for p in paper["positions"]]
    floating = sum(p["floating_usd"] for p in paper_positions)
    paper_account = {
        "mode": MODE_PAPER,
        "starting_balance": float(paper["starting_balance"]),
        "balance": round(float(paper["balance"]), 4),
        "equity": round(float(paper["balance"]) + floating, 4),
        "floating_usd": round(floating, 4),
        "open_positions": paper_positions,
        "daily": paper_daily,
        "trades_count": len(paper["trades"]),
        "risk_budget_usd": round(float(paper["balance"]) * cfg.risk_pct / 100.0, 4),
        "limits": {
            "risk_pct": cfg.risk_pct,
            "max_daily_loss_pct": cfg.max_daily_loss_pct,
            "max_trades_per_day": cfg.max_trades_per_day,
            "max_losses_per_day": cfg.max_losses_per_day,
        },
    }
    live = state["live"]
    live_positions = live_positions or []
    live_enriched = []
    for p in live["positions"]:
        item = dict(p)
        live_enriched.append(_enrich_position(item, price, cfg))
    if live_balance is None:
        live_balance = _cached_live_balance(state)
    live_account = {
        "mode": MODE_LIVE,
        "balance": round(float(live_balance), 4) if live_balance is not None else None,
        "balance_updated_at": live.get("balance_updated_at"),
        "open_positions": live_enriched,
        "trades_count": len(live.get("trades", [])),
    }
    active = paper_account if mode == MODE_PAPER else live_account
    return {
        "mode": mode,
        **active,
        "paper": paper_account,
        "live": live_account,
        "session": session,
        "market_price": round(price, 5) if price else None,
        "execution": public_execution_settings(state),
        "updated_at": _iso(now),
    }


def account_view(now: datetime | None = None) -> dict[str, Any]:
    now = now or _utc_now()
    cfg = DEFAULT_CONFIG

    def _do(state: dict[str, Any]) -> dict[str, Any]:
        _sync_state(state, now, cfg)
        ex = state.get("execution", {})
        if ex.get("mode") == MODE_LIVE and ex.get("bridge_token"):
            _fetch_live_balance(state, ex, timeout=2.0)
        return _account_snapshot(state, now, cfg)

    return storage.mutate_state(_do)


def close_position(ticket: str, *, price: float | None = None, reason: str = "manual",
                   now: datetime | None = None) -> dict[str, Any]:
    now = now or _utc_now()
    cfg = DEFAULT_CONFIG
    if not ticket or len(ticket) > 48:
        raise ExecutionError("Ticket invalide.", 400)

    def _do(state: dict[str, Any]) -> dict[str, Any]:
        live = state["live"]
        live_pos = next((p for p in live["positions"] if p["ticket"] == ticket or str(p.get("mt5_ticket")) == ticket), None)
        if live_pos is not None:
            ex = state["execution"]
            _ensure_bridge_settings(ex)
            try:
                resp = _bridge_call("POST", "/close", ex, {"ticket": live_pos.get("mt5_ticket")})
            except BridgeError as exc:
                raise ExecutionError(f"Clôture refusée par MT5 : {exc}", 502) from exc
            profit = float(resp.get("profit") or 0.0)
            exit_price = float(resp.get("close_price") or live_pos["entry"])
            trade = {
                "ticket": live_pos["ticket"], "mt5_ticket": live_pos.get("mt5_ticket"),
                "mode": MODE_LIVE, "symbol": live_pos.get("symbol", cfg.symbol),
                "side": live_pos["side"], "lots": live_pos["lots"],
                "entry": live_pos["entry"], "exit": round(exit_price, 5),
                "sl": live_pos["sl"], "tp": live_pos["tp"],
                "opened_at": live_pos["opened_at"], "closed_at": _iso(now),
                "pnl_usd": round(profit, 4),
                "pnl_pct": round(profit / float(live_pos.get("risk_usd") or 1.0), 3),
                "r_multiple": round(profit / float(live_pos.get("risk_usd") or 1.0), 3),
                "reason": "manual", "detail": "Clôture réelle via pont MT5",
                "plan_id": live_pos.get("plan_id"),
            }
            live["positions"] = [p for p in live["positions"] if p["ticket"] != live_pos["ticket"]]
            live.setdefault("trades", []).append(trade)
            _event(state, "close_live", f"{live_pos['ticket']} clôturé via MT5 · P&L {profit:+.2f} $", {"ticket": live_pos["ticket"]})
            balance = _fetch_live_balance(state, ex, timeout=3.0)
            if balance is None:
                cached = _cached_live_balance(state)
                if cached is not None:
                    balance = round(cached + profit, 4)
                    live["balance"] = balance
                    live["balance_updated_at"] = _iso(now)
            return {
                "ok": True, "mode": MODE_LIVE, "trade": trade,
                "message": f"Position {live_pos['ticket']} clôturée via MT5 ({profit:+.2f} $).",
                "account": _account_snapshot(state, now, cfg, live_balance=balance),
            }

        paper = state["paper"]
        pos = next((p for p in paper["positions"] if p["ticket"] == ticket), None)
        if pos is None:
            raise ExecutionError("Position introuvable (déjà clôturée ?).", 404)
        exit_price = float(price) if price is not None else _market_price()
        if exit_price is None:
            raise ExecutionError("Prix de marché indisponible pour clôturer la position.", 503)
        human = {"manual": "manuelle", "tp": "take profit", "sl": "stop loss"}.get(reason, reason or "manuelle")
        trade = _close_paper_position(state, pos, exit_price, now, reason or "manual",
                                      f"Clôture {human} au cours {exit_price:.5f}", cfg)
        return {
            "ok": True, "mode": MODE_PAPER, "trade": trade,
            "message": f"Position {ticket} clôturée à {trade['exit']:.5f} · P&L {trade['pnl_usd']:+.2f} $.",
            "account": _account_snapshot(state, now, cfg),
        }

    return storage.mutate_state(_do)


def reset_paper(now: datetime | None = None) -> dict[str, Any]:
    now = now or _utc_now()
    cfg = DEFAULT_CONFIG

    def _do(state: dict[str, Any]) -> dict[str, Any]:
        start = float(state["paper"].get("starting_balance", cfg.initial_balance))
        state["paper"] = {
            "starting_balance": start, "balance": start, "positions": [], "trades": [],
            "next_ticket": 1, "day": {"date": now.astimezone(timezone.utc).date().isoformat(), "start_balance": start},
        }
        _event(state, "reset", f"Compte de simulation réinitialisé à {start:.2f} $")
        return {
            "ok": True, "message": f"Simulation réinitialisée : {start:.2f} $.",
            "account": _account_snapshot(state, now, cfg),
        }

    return storage.mutate_state(_do)


# ---------------------------------------------------------------------------
# Journal
# ---------------------------------------------------------------------------

def journal(limit: int = 200) -> dict[str, Any]:
    state = storage.load_state()
    cfg = DEFAULT_CONFIG
    paper = state["paper"]
    live = state["live"]
    trades = list(paper["trades"]) + list(live.get("trades", []))
    trades.sort(key=lambda t: t.get("closed_at", ""), reverse=True)
    direction_wins = [t for t in trades if float(t.get("pnl_usd", 0)) > 0]
    losses = [t for t in trades if float(t.get("pnl_usd", 0)) <= 0]
    gross_profit = sum(float(t["pnl_usd"]) for t in direction_wins)
    gross_loss = -sum(float(t["pnl_usd"]) for t in losses)
    paper_trades = sorted(paper["trades"], key=lambda t: t.get("closed_at", ""))
    equity = [{"time": paper.get("created_at", ""), "balance": float(paper["starting_balance"]), "ticket": None}]
    for t in paper_trades:
        equity.append({"time": t["closed_at"], "balance": float(t["balance_after"]), "ticket": t["ticket"]})
    mark = _market_price()
    open_positions = [_enrich_position(p, mark, cfg) for p in paper["positions"] + live.get("positions", [])]
    return {
        "trades": trades[:limit],
        "stats": {
            "total_trades": len(trades),
            "wins": len(direction_wins),
            "losses": len(losses),
            "win_rate_pct": round(len(direction_wins) / len(trades) * 100.0, 1) if trades else 0.0,
            "net_pnl_usd": round(sum(float(t.get("pnl_usd", 0)) for t in trades), 4),
            "gross_profit_usd": round(gross_profit, 4),
            "gross_loss_usd": round(gross_loss, 4),
            "profit_factor": round(gross_profit / gross_loss, 2) if gross_loss > 0 else None,
            "avg_r": round(sum(float(t.get("r_multiple", 0)) for t in trades) / len(trades), 2) if trades else 0.0,
            "best_usd": round(max((float(t["pnl_usd"]) for t in trades), default=0.0), 4),
            "worst_usd": round(min((float(t["pnl_usd"]) for t in trades), default=0.0), 4),
        },
        "equity": equity,
        "open_positions": open_positions,
        "analyses": list(reversed(state.get("analyses", [])[-30:])),
        "events": list(reversed(state.get("events", [])[-40:])),
    }


# ---------------------------------------------------------------------------
# Réglages d'exécution
# ---------------------------------------------------------------------------

def public_execution_settings(state: dict[str, Any] | None = None) -> dict[str, Any]:
    state = state or storage.load_state()
    ex = state.get("execution", {})
    return {
        "mode": ex.get("mode", MODE_PAPER),
        "bridge_url": ex.get("bridge_url", "http://127.0.0.1:8787"),
        "symbol": ex.get("symbol", DEFAULT_CONFIG.symbol),
        "token_set": bool(ex.get("bridge_token")),
        "confirm_phrase": CONFIRM_PHRASE,
        "modes": [MODE_PAPER, MODE_LIVE],
        "paper_starting_balance": float(state.get("paper", {}).get("starting_balance", 20.0)),
    }


def get_execution_settings() -> dict[str, Any]:
    return public_execution_settings()


def update_execution_settings(payload: dict[str, Any]) -> dict[str, Any]:
    def _do(state: dict[str, Any]) -> dict[str, Any]:
        ex = state["execution"]
        if "mode" in payload and payload["mode"] is not None:
            mode = str(payload["mode"]).strip().lower()
            if mode not in (MODE_PAPER, MODE_LIVE):
                raise ExecutionError("Mode inconnu : choisissez « paper » ou « live ».", 422)
            ex["mode"] = mode
        if "bridge_url" in payload and payload["bridge_url"] is not None:
            url = str(payload["bridge_url"]).strip().rstrip("/")
            if url and not LOOPBACK_URL_RE.match(url + "/"):
                raise ExecutionError("Le pont doit rester local : http://127.0.0.1:8787 (ou localhost).", 422)
            ex["bridge_url"] = url or "http://127.0.0.1:8787"
        if payload.get("clear_bridge_token"):
            ex["bridge_token"] = ""
        elif payload.get("bridge_token"):
            token = str(payload["bridge_token"]).strip()
            if len(token) > 256 or any(ord(ch) < 32 for ch in token):
                raise ExecutionError("Jeton invalide (256 caractères maximum, sans caractères de contrôle).", 422)
            ex["bridge_token"] = token
        if "symbol" in payload and payload["symbol"] is not None:
            symbol = str(payload["symbol"]).strip()
            if not SYMBOL_RE.match(symbol):
                raise ExecutionError("Symbole invalide (ex. EURUSDm).", 422)
            ex["symbol"] = symbol
        _event(state, "settings", "Réglages d'exécution mis à jour", {"mode": ex["mode"]})
        return public_execution_settings(state)

    return storage.mutate_state(_do)


def test_bridge(now: datetime | None = None) -> dict[str, Any]:
    state = storage.load_state()
    ex = state["execution"]
    if not ex.get("bridge_token"):
        return {"ok": False, "reachable": False, "mt5_connected": False,
                "message": "Aucun jeton configuré : renseigne le token affiché par le pont MT5.", "latency_ms": None}
    started = time.perf_counter()
    try:
        health = _bridge_call("GET", "/health", ex, timeout=3.5)
    except BridgeError as exc:
        return {"ok": False, "reachable": False, "mt5_connected": False,
                "message": str(exc), "latency_ms": round((time.perf_counter() - started) * 1000)}
    latency = round((time.perf_counter() - started) * 1000)
    if not health.get("mt5_connected"):
        return {"ok": False, "reachable": True, "mt5_connected": False, "latency_ms": latency,
                "message": health.get("message") or "Pont joignable, mais MT5 n'est pas connecté."}
    account = None
    try:
        symbol = ex.get("symbol") or DEFAULT_CONFIG.symbol
        data = _bridge_call("GET", f"/account?symbol={symbol}", ex, timeout=3.5).get("account")
        if data:
            account = {
                "login": data.get("login"), "server": data.get("server"),
                "currency": data.get("currency"), "balance": data.get("balance"),
                "equity": data.get("equity"), "leverage": data.get("leverage"),
                "pip_value_per_lot": data.get("pip_value_per_lot"),
                "contract_size": data.get("contract_size"),
            }
    except BridgeError:
        account = None
    return {"ok": True, "reachable": True, "mt5_connected": True, "latency_ms": latency,
            "account": account, "message": "Pont MT5 opérationnel."}
