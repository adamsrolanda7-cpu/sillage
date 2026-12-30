"""Moteur de stratégie SILLAGE — EUR/USD H1 Trend Pullback.

Ce module est la source de vérité unique partagée par :
- le backtest historique,
- l'analyse d'une capture d'écran,
- le contrôle des risques avant exécution.

Aucune magie, aucun apprentissage automatique : des règles déterministes.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd

PIP = 0.0001


@dataclass
class StrategyConfig:
    # Instrument
    symbol: str = "EURUSDm"
    display_symbol: str = "EUR/USD"
    timeframe: str = "H1"
    contract_size: float = 1_000.0       # Exness Standard Cent : 1 lot = 1 000 unités
    pip_size: float = 0.0001
    pip_value_per_lot: float = 0.10      # USD par pip et par lot (Standard Cent)
    lot_step: float = 0.01
    min_lot: float = 0.01
    max_lot: float = 200.0
    leverage: float = 500.0
    account_type: str = "Exness Standard Cent"

    # Indicateurs
    ema_fast: int = 50
    ema_slow: int = 200
    d1_ema: int = 200
    use_d1_filter: bool = True
    rsi_period: int = 14
    rsi_mid: float = 50.0
    rsi_pullback_low: float = 40.0
    rsi_pullback_high: float = 60.0
    rsi_lookback: int = 5
    atr_period: int = 14
    sl_atr_mult: float = 1.5
    tp_r_multiple: float = 2.0
    min_sl_pips: float = 8.0
    max_sl_pips: float = 38.0

    # Session (UTC — Abidjan est sur UTC toute l'année)
    session_start: int = 7
    session_end: int = 17
    friday_last_entry: int = 15
    friday_close: int = 20
    close_on_friday: bool = True

    # Risque
    initial_balance: float = 20.0
    risk_pct: float = 1.0
    max_daily_loss_pct: float = 3.0
    max_trades_per_day: int = 2
    max_losses_per_day: int = 2
    max_spread_pips: float = 2.5
    max_spread_to_sl_pct: float = 25.0
    max_margin_pct: float = 20.0

    # Gestion de position
    break_even_at_r: float = 1.0
    break_even_buffer_pips: float = 1.0
    trail_start_r: float = 1.5
    trail_atr_mult: float = 1.5

    # Coûts (backtest)
    spread_pips: float = 1.2
    slip_pips: float = 0.2

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


DEFAULT_CONFIG = StrategyConfig()


# ---------------------------------------------------------------------------
# Indicateurs (mêmes formules que l'EA MT5 et le backtest de référence)
# ---------------------------------------------------------------------------

def ema(series: pd.Series, period: int) -> pd.Series:
    return series.ewm(span=period, adjust=False).mean()


def wilder_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = (-delta).clip(lower=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - 100.0 / (1.0 + rs)
    return rsi.where(avg_loss != 0.0, 100.0)


def wilder_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, adjust=False, min_periods=period).mean()


def prepare_market_frame(h1: pd.DataFrame, d1: pd.DataFrame, cfg: StrategyConfig = DEFAULT_CONFIG) -> pd.DataFrame:
    """Ajoute les indicateurs H1 et le filtre D1 sans lookahead."""
    df = h1.copy()
    df["ema_fast"] = ema(df["close"], cfg.ema_fast)
    df["ema_slow"] = ema(df["close"], cfg.ema_slow)
    df["rsi"] = wilder_rsi(df["close"], cfg.rsi_period)
    df["atr"] = wilder_atr(df, cfg.atr_period)

    d1 = d1.copy()
    d1["d1_ema"] = ema(d1["close"], cfg.d1_ema)
    d1["d1_close"] = d1["close"]
    d1 = d1[["d1_ema", "d1_close"]]
    d1.index = d1.index.tz_convert("UTC").normalize()
    d1 = d1[~d1.index.duplicated(keep="last")].sort_index()

    df["date"] = df.index.tz_convert("UTC").normalize()
    df["ts"] = df.index
    d1_reset = d1.sort_index().reset_index()
    d1_reset = d1_reset.rename(columns={d1_reset.columns[0]: "date"})
    df = pd.merge_asof(
        df.sort_values("date"),
        d1_reset,
        on="date",
        direction="backward",
        allow_exact_matches=False,
    )
    df = df.set_index("ts").sort_index()
    df.index.name = None
    return df


# ---------------------------------------------------------------------------
# Règles de la stratégie
# ---------------------------------------------------------------------------

def is_entry_time(ts: pd.Timestamp, cfg: StrategyConfig = DEFAULT_CONFIG) -> bool:
    dow = ts.weekday()  # 0=lundi ... 6=dimanche
    hour = ts.hour
    if dow > 4:
        return False
    if not (cfg.session_start <= hour < cfg.session_end):
        return False
    if dow == 4 and hour >= cfg.friday_last_entry:
        return False
    return True


def signal_from_values(
    *,
    close: float,
    ema_fast: float,
    ema_slow: float,
    d1_close: float | None,
    d1_ema: float | None,
    rsi_prev: float,
    rsi_now: float,
    rsi_lookback_min: float,
    rsi_lookback_max: float,
    cfg: StrategyConfig = DEFAULT_CONFIG,
) -> int:
    """Renvoie +1 (achat), -1 (vente) ou 0. Les NaN doivent être filtrés avant."""
    for val in (close, ema_fast, ema_slow, rsi_prev, rsi_now, rsi_lookback_min, rsi_lookback_max):
        if val is None or (isinstance(val, float) and math.isnan(val)):
            return 0
    d1_up = d1_down = True
    if cfg.use_d1_filter:
        if d1_close is None or d1_ema is None or math.isnan(d1_close) or math.isnan(d1_ema):
            return 0
        d1_up = d1_close > d1_ema
        d1_down = d1_close < d1_ema

    if (
        d1_up
        and ema_fast > ema_slow
        and close > ema_slow
        and rsi_prev <= cfg.rsi_mid
        and rsi_now > cfg.rsi_mid
        and rsi_lookback_min <= cfg.rsi_pullback_low
    ):
        return 1
    if (
        d1_down
        and ema_fast < ema_slow
        and close < ema_slow
        and rsi_prev >= cfg.rsi_mid
        and rsi_now < cfg.rsi_mid
        and rsi_lookback_max >= cfg.rsi_pullback_high
    ):
        return -1
    return 0


def add_signals(df: pd.DataFrame, cfg: StrategyConfig = DEFAULT_CONFIG) -> pd.DataFrame:
    """Ajoute la colonne `signal` (évaluée sur barre clôturée)."""
    out = df.copy()
    rsi = out["rsi"]
    prev_rsi = rsi.shift(1)
    lookback = cfg.rsi_lookback
    rsi_min = prev_rsi.rolling(lookback).min()
    rsi_max = prev_rsi.rolling(lookback).max()

    close = out["close"].to_numpy(dtype=float)
    ef = out["ema_fast"].to_numpy(dtype=float)
    es = out["ema_slow"].to_numpy(dtype=float)
    d1c = out["d1_close"].to_numpy(dtype=float) if "d1_close" in out else np.full(len(out), np.nan)
    d1e = out["d1_ema"].to_numpy(dtype=float) if "d1_ema" in out else np.full(len(out), np.nan)
    rp = prev_rsi.to_numpy(dtype=float)
    rn = rsi.to_numpy(dtype=float)
    rmin = rsi_min.to_numpy(dtype=float)
    rmax = rsi_max.to_numpy(dtype=float)

    signals = np.zeros(len(out), dtype=int)
    for i in range(len(out)):
        if math.isnan(ef[i]) or math.isnan(es[i]) or math.isnan(rn[i]) or math.isnan(rp[i]):
            continue
        signals[i] = signal_from_values(
            close=close[i], ema_fast=ef[i], ema_slow=es[i],
            d1_close=d1c[i], d1_ema=d1e[i],
            rsi_prev=rp[i], rsi_now=rn[i],
            rsi_lookback_min=rmin[i], rsi_lookback_max=rmax[i],
            cfg=cfg,
        )
    out["signal"] = signals
    return out


# ---------------------------------------------------------------------------
# Taille de position et contrôle des risques
# ---------------------------------------------------------------------------

def pips_from_price(distance: float, cfg: StrategyConfig = DEFAULT_CONFIG) -> float:
    return round(abs(distance) / cfg.pip_size, 2)


def position_size(balance: float, sl_pips: float, cfg: StrategyConfig = DEFAULT_CONFIG,
                  risk_pct: float | None = None) -> dict[str, Any]:
    """Calcule le lot Standard Cent, arrondi vers le bas au pas de 0,01."""
    rp = cfg.risk_pct if risk_pct is None else risk_pct
    risk_budget = max(0.0, balance * rp / 100.0)
    loss_per_lot = sl_pips * cfg.pip_value_per_lot
    raw_lots = risk_budget / loss_per_lot if loss_per_lot > 0 else 0.0
    steps = math.floor(raw_lots / cfg.lot_step + 1e-9)
    lots = round(steps * cfg.lot_step, 2)
    lots = min(lots, cfg.max_lot)
    if lots < cfg.min_lot:
        return {
            "ok": False, "lots": 0.0, "risk_budget_usd": round(risk_budget, 4),
            "risk_usd": 0.0, "risk_pct": 0.0, "loss_per_lot_usd": round(loss_per_lot, 4),
            "reason": f"Lot minimum {cfg.min_lot:.2f} trop risqué pour ce stop ({sl_pips:.1f} pips).",
        }
    risk_usd = lots * loss_per_lot
    return {
        "ok": True, "lots": lots, "risk_budget_usd": round(risk_budget, 4),
        "risk_usd": round(risk_usd, 4),
        "risk_pct": round(risk_usd / balance * 100.0, 3) if balance else 0.0,
        "loss_per_lot_usd": round(loss_per_lot, 4),
        "reason": "",
    }


def margin_required(lots: float, price: float, cfg: StrategyConfig = DEFAULT_CONFIG) -> float:
    notional = lots * cfg.contract_size * price
    return round(notional / cfg.leverage, 4)


def session_status(now: datetime | None = None, cfg: StrategyConfig = DEFAULT_CONFIG) -> dict[str, Any]:
    """Fenêtre de trading en UTC (Abidjan = UTC)."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    dow, hour = now.weekday(), now.hour
    is_open = (
        dow <= 4
        and cfg.session_start <= hour < cfg.session_end
        and not (dow == 4 and hour >= cfg.friday_last_entry)
    )
    if dow > 4:
        label = "Week-end — marché fermé"
    elif dow == 4 and hour >= cfg.friday_last_entry:
        label = "Vendredi — plus d'entrée après 15h UTC"
    elif hour < cfg.session_start:
        label = "Avant Londres — entrées dès 07h UTC"
    elif hour >= cfg.session_end:
        label = "Après la session — entrées closes à 17h UTC"
    else:
        label = "Session Londres / New York ouverte"
    return {
        "is_open": is_open,
        "label": label,
        "utc_time": now.isoformat(timespec="seconds"),
        "utc_hour": now.hour,
        "weekday": dow,
        "window": f"{cfg.session_start:02d}h–{cfg.session_end:02d}h UTC",
        "friday_last_entry": f"{cfg.friday_last_entry:02d}h UTC",
        "friday_close": f"{cfg.friday_close:02d}h UTC",
        "abidjan_note": "Abidjan est sur UTC : mêmes horaires.",
    }


def check_risk(
    *,
    side: str,
    entry: float,
    sl: float,
    tp: float,
    balance: float,
    cfg: StrategyConfig = DEFAULT_CONFIG,
    session_open: bool = True,
    open_positions: int = 0,
    trades_today: int = 0,
    losses_today: int = 0,
    daily_pnl_pct: float = 0.0,
    spread_pips: float | None = None,
    allow_outside_session: bool = False,
    confidence: float | None = None,
) -> dict[str, Any]:
    """Contrôle complet avant exécution. Renvoie checks + décision."""
    checks: list[dict[str, str]] = []
    spread = cfg.spread_pips if spread_pips is None else spread_pips
    direction = 1 if side.upper() == "BUY" else -1
    sl_dist = abs(entry - sl)
    tp_dist = abs(tp - entry)
    sl_pips = round(sl_dist / cfg.pip_size, 2)
    tp_pips = round(tp_dist / cfg.pip_size, 2)
    rr = round(tp_dist / sl_dist, 2) if sl_dist > 0 else 0.0

    def add(key: str, label: str, ok: bool, detail: str, warn_only: bool = False) -> None:
        checks.append({
            "key": key, "label": label,
            "status": "pass" if ok else ("warn" if warn_only else "fail"),
            "detail": detail,
        })

    # 1. Géométrie de l'ordre
    geometry_ok = sl_dist > 0 and tp_dist > 0 and (
        (direction > 0 and sl < entry < tp) or (direction < 0 and tp < entry < sl)
    )
    add("geometry", "Géométrie SL / TP", geometry_ok,
        f"SL {sl_pips:.1f} pips · TP {tp_pips:.1f} pips · R:R 1:{rr:.2f}" if geometry_ok
        else "Le stop et le target ne sont pas du bon côté de l'entrée.")
    add("rr", "Ratio risque / rendement", rr >= cfg.tp_r_multiple * 0.9,
        f"Objectif {cfg.tp_r_multiple:.1f}R · actuel {rr:.2f}R")
    add("sl_bounds", "Distance de stop cohérente", cfg.min_sl_pips <= sl_pips <= cfg.max_sl_pips,
        f"{sl_pips:.1f} pips (plage {cfg.min_sl_pips:.0f}–{cfg.max_sl_pips:.0f})")

    # 2. Taille de position
    size = position_size(balance, sl_pips, cfg)
    lots = size["lots"]
    add("lot", "Taille de position", bool(size["ok"]),
        f"{lots:.2f} lot · risque {size['risk_usd']:.3f} $ ({size['risk_pct']:.2f} %)" if size["ok"]
        else size["reason"])

    # 3. Limites de risque
    add("risk_cap", "Risque ≤ 1 % du capital", bool(size["ok"]) and size["risk_pct"] <= cfg.risk_pct * 1.05,
        f"Budget {balance * cfg.risk_pct / 100:.2f} $ · réel {size['risk_usd']:.2f} $")
    margin = margin_required(lots, entry, cfg) if lots else 0.0
    margin_pct = margin / balance * 100.0 if balance else 0.0
    add("margin", "Marge ≤ 20 % du capital", margin_pct <= cfg.max_margin_pct,
        f"{margin:.2f} $ de marge ({margin_pct:.1f} %) · levier 1:{cfg.leverage:.0f}")
    add("spread", "Spread maîtrisé", spread <= cfg.max_spread_pips and (sl_pips <= 0 or spread / sl_pips * 100 <= cfg.max_spread_to_sl_pct),
        f"{spread:.2f} pips estimés (max {cfg.max_spread_pips:.1f} et ≤ {cfg.max_spread_to_sl_pct:.0f} % du SL)")

    # 4. Discipline de session et journalière
    if session_open:
        add("session", "Fenêtre de session", True, "Dans la plage 07h–17h UTC.")
    else:
        add("session", "Fenêtre de session", False,
            "Hors session : 07h–17h UTC (vendredi avant 15h).",
            warn_only=allow_outside_session)
    add("one_position", "Une seule position à la fois", open_positions == 0,
        "Aucune position ouverte." if open_positions == 0 else f"{open_positions} position(s) déjà ouverte(s).")
    add("daily_trades", "Maximum 2 trades par jour", trades_today < cfg.max_trades_per_day,
        f"{trades_today}/{cfg.max_trades_per_day} aujourd'hui.")
    add("daily_losses", "Maximum 2 pertes par jour", losses_today < cfg.max_losses_per_day,
        f"{losses_today}/{cfg.max_losses_per_day} aujourd'hui.")
    add("daily_loss", "Perte journalière < 3 %", daily_pnl_pct > -cfg.max_daily_loss_pct,
        f"P&L du jour {daily_pnl_pct:+.2f} % (limite -{cfg.max_daily_loss_pct:.1f} %).")
    if confidence is not None:
        add("confidence", "Qualité du setup", confidence >= 55,
            f"Score de confluence {confidence:.0f}/100 (seuil 55).")

    blocking = [c for c in checks if c["status"] == "fail"]
    return {
        "checks": checks,
        "decision": "approved" if not blocking else "blocked",
        "blocking": blocking,
        "warnings": [c for c in checks if c["status"] == "warn"],
        "volume": lots,
        "sl_pips": sl_pips,
        "tp_pips": tp_pips,
        "rr": rr,
        "risk_usd": size["risk_usd"],
        "risk_budget_usd": size["risk_budget_usd"],
        "risk_pct_actual": size["risk_pct"],
        "margin_usd": margin,
        "margin_pct": round(margin_pct, 2),
    }


def build_plan_from_setup(
    *,
    side: str,
    entry: float,
    atr_price: float,
    balance: float,
    cfg: StrategyConfig = DEFAULT_CONFIG,
    confidence: float = 72.0,
    now: datetime | None = None,
    session_open: bool | None = None,
    allow_outside_session: bool = True,
    source: str = "vision",
    extra_warnings: list[str] | None = None,
) -> dict[str, Any]:
    """Construit un plan de trade complet depuis un setup directionnel.

    SL = 1.5 × ATR (borné), TP = 2R, taille calculée sur le risque de 1 %.
    """
    direction = 1 if side.upper() == "BUY" else -1
    atr_pips = atr_price / cfg.pip_size
    sl_pips = max(cfg.min_sl_pips, min(cfg.max_sl_pips, cfg.sl_atr_mult * atr_pips))
    sl_dist = sl_pips * cfg.pip_size
    sl = round(entry - direction * sl_dist, 5)
    tp = round(entry + direction * sl_dist * cfg.tp_r_multiple, 5)
    entry = round(entry, 5)

    sess = session_status(now, cfg)
    if session_open is None:
        session_open = sess["is_open"]

    risk = check_risk(
        side=side, entry=entry, sl=sl, tp=tp, balance=balance, cfg=cfg,
        session_open=bool(session_open), open_positions=0, trades_today=0,
        losses_today=0, daily_pnl_pct=0.0,
        allow_outside_session=allow_outside_session, confidence=confidence,
    )
    warnings = list(extra_warnings or [])
    if not session_open:
        warnings.append("Hors fenêtre d'entrée : le plan est valable en simulation, pas pour un ordre réel immédiat.")
    if source == "vision":
        warnings.append("Niveaux déduits de la capture : vérifie le prix courant et la distance de stop sur ta plateforme avant d'exécuter.")

    levels = [
        {"key": "entry", "label": "Entrée", "price": entry,
         "detail": "Au marché (Ask pour un achat, Bid pour une vente)"},
        {"key": "sl", "label": "Stop loss", "price": sl,
         "detail": f"−{sl_pips:.1f} pips · 1,5 × ATR" if direction > 0 else f"+{sl_pips:.1f} pips · 1,5 × ATR"},
        {"key": "tp", "label": "Take profit", "price": tp,
         "detail": f"+{sl_pips * cfg.tp_r_multiple:.1f} pips · {cfg.tp_r_multiple:.1f}R"},
    ]
    return {
        "side": side.upper(),
        "bias": side.upper(),
        "entry": entry,
        "sl": sl,
        "tp": tp,
        "sl_pips": round(sl_pips, 2),
        "tp_pips": round(sl_pips * cfg.tp_r_multiple, 2),
        "rr": cfg.tp_r_multiple,
        "atr_pips": round(atr_pips, 2),
        "volume": risk["volume"],
        "risk_usd": risk["risk_usd"],
        "risk_pct_actual": risk["risk_pct_actual"],
        "risk_budget_usd": risk["risk_budget_usd"],
        "margin_usd": risk["margin_usd"],
        "margin_pct": risk["margin_pct"],
        "confidence": round(confidence, 1),
        "levels": levels,
        "checks": risk["checks"],
        "decision": risk["decision"],
        "blocking": risk["blocking"],
        "warnings": warnings,
        "session": sess,
        "session_open": bool(session_open),
        "source": source,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def config_public(cfg: StrategyConfig = DEFAULT_CONFIG) -> dict[str, Any]:
    """Paramètres exposés à l'interface (sans détails internes inutiles)."""
    return {
        "symbol": cfg.symbol,
        "display_symbol": cfg.display_symbol,
        "timeframe": cfg.timeframe,
        "account_type": cfg.account_type,
        "initial_balance": cfg.initial_balance,
        "risk_pct": cfg.risk_pct,
        "max_daily_loss_pct": cfg.max_daily_loss_pct,
        "max_trades_per_day": cfg.max_trades_per_day,
        "max_losses_per_day": cfg.max_losses_per_day,
        "leverage": cfg.leverage,
        "ema_fast": cfg.ema_fast,
        "ema_slow": cfg.ema_slow,
        "d1_ema": cfg.d1_ema,
        "rsi_period": cfg.rsi_period,
        "rsi_pullback_low": cfg.rsi_pullback_low,
        "rsi_pullback_high": cfg.rsi_pullback_high,
        "rsi_lookback": cfg.rsi_lookback,
        "atr_period": cfg.atr_period,
        "sl_atr_mult": cfg.sl_atr_mult,
        "tp_r_multiple": cfg.tp_r_multiple,
        "min_sl_pips": cfg.min_sl_pips,
        "max_sl_pips": cfg.max_sl_pips,
        "session_start": cfg.session_start,
        "session_end": cfg.session_end,
        "friday_last_entry": cfg.friday_last_entry,
        "friday_close": cfg.friday_close,
        "spread_pips": cfg.spread_pips,
        "slip_pips": cfg.slip_pips,
        "pip_value_per_lot": cfg.pip_value_per_lot,
        "contract_size": cfg.contract_size,
        "lot_step": cfg.lot_step,
        "min_lot": cfg.min_lot,
    }
