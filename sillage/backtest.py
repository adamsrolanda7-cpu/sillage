"""Backtest déterministe de la stratégie SILLAGE (EUR/USD H1 Trend Pullback)."""
from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import numpy as np
import pandas as pd

from .strategy import (
    DEFAULT_CONFIG, PIP, StrategyConfig, add_signals, is_entry_time,
    position_size, prepare_market_frame,
)


def _empty_stats(cfg: StrategyConfig, source: str) -> dict[str, Any]:
    return {
        "initial_balance": cfg.initial_balance,
        "final_balance": cfg.initial_balance,
        "total_return_pct": 0.0,
        "total_pnl_usd": 0.0,
        "trades": 0,
        "trades_per_week": 0.0,
        "win_rate_pct": 0.0,
        "avg_r": 0.0,
        "profit_factor": 0.0,
        "max_drawdown_pct": 0.0,
        "max_drawdown_usd": 0.0,
        "avg_bars_held": 0.0,
        "avg_sl_pips": 0.0,
        "max_consecutive_losses": 0,
        "best_trade_r": 0.0,
        "worst_trade_r": 0.0,
        "period_start": "",
        "period_end": "",
        "spread_pips": cfg.spread_pips,
        "slip_pips": cfg.slip_pips,
        "risk_pct": cfg.risk_pct,
        "source": source,
        "skipped_signals": 0,
    }


def _run_core(df: pd.DataFrame, cfg: StrategyConfig, *, use_lot_rounding: bool) -> dict[str, Any]:
    spread = cfg.spread_pips * PIP
    slip = cfg.slip_pips * PIP
    cost = spread + slip

    opens = df["open"].to_numpy(dtype=float)
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    atrs = df["atr"].to_numpy(dtype=float)
    sigs = df["signal"].to_numpy(dtype=int)
    idx = df.index

    balance = float(cfg.initial_balance)
    initial_balance = balance
    peak_balance = balance
    max_dd = 0.0
    max_dd_usd = 0.0
    trades: list[dict[str, Any]] = []
    equity_curve: list[dict[str, Any]] = []
    skipped = 0

    pos: dict[str, Any] | None = None
    current_day = idx[0].date() if len(idx) else None
    day_start_balance = balance
    trades_today = 0
    losses_today = 0

    n = len(df)
    for i in range(n):
        ts = idx[i]
        if pos is not None:
            exit_price = None
            exit_reason = None
            direction = pos["dir"]
            sl = pos["sl"]
            tp = pos["tp"]
            o, h, l, c = opens[i], highs[i], lows[i], closes[i]

            is_friday_close = (
                cfg.close_on_friday and ts.weekday() == 4 and ts.hour >= cfg.friday_close
            )
            week_end = i + 1 < n and (idx[i + 1] - ts) > pd.Timedelta(hours=3)

            if is_friday_close:
                exit_price = o
                exit_reason = "friday_close"
            elif week_end:
                exit_price = c
                exit_reason = "week_end"
            elif direction > 0:
                if l <= sl:
                    exit_price = min(o, sl)
                    exit_reason = "sl"
                elif h >= tp:
                    exit_price = max(o, tp)
                    exit_reason = "tp"
            else:
                if h >= sl:
                    exit_price = max(o, sl)
                    exit_reason = "sl"
                elif l <= tp:
                    exit_price = min(o, tp)
                    exit_reason = "tp"

            if exit_price is not None:
                gross = (exit_price - pos["entry"]) * direction
                net = gross - cost
                r_mult = net / pos["risk_dist"]
                if pos["use_rounding"]:
                    pnl = pos["risk_usd"] * r_mult
                else:
                    pnl = balance * (cfg.risk_pct / 100.0) * r_mult
                prev_balance = balance
                balance += pnl
                if pnl < 0:
                    losses_today += 1
                trades.append({
                    "id": len(trades) + 1,
                    "entry_time": pos["entry_time"].isoformat(),
                    "exit_time": ts.isoformat(),
                    "side": "BUY" if direction > 0 else "SELL",
                    "entry": round(float(pos["entry"]), 5),
                    "exit": round(float(exit_price), 5),
                    "sl_initial": round(float(pos["sl_initial"]), 5),
                    "tp_initial": round(float(pos["tp_initial"]), 5),
                    "sl_pips": round(float(pos["risk_dist"] / PIP), 2),
                    "lots": round(float(pos["lots"]), 2) if pos["use_rounding"] else None,
                    "risk_usd": round(float(pos["risk_usd"]), 4) if pos["use_rounding"] else None,
                    "r_multiple": round(float(r_mult), 4),
                    "pnl_usd": round(float(pnl), 4),
                    "pnl_pct": round(float(pnl / prev_balance * 100.0), 3) if prev_balance else 0.0,
                    "balance": round(float(balance), 4),
                    "reason": exit_reason,
                    "bars_held": i - pos["entry_bar"],
                })
                equity_curve.append({
                    "time": ts.isoformat(),
                    "balance": round(float(balance), 4),
                    "trade_id": len(trades),
                })
                pos = None
                peak_balance = max(peak_balance, balance)
                dd = (peak_balance - balance) / peak_balance if peak_balance > 0 else 0.0
                max_dd = max(max_dd, dd)
                max_dd_usd = max(max_dd_usd, peak_balance - balance)
            else:
                direction = pos["dir"]
                entry = pos["entry"]
                risk = pos["risk_dist"]
                profit_dist = (c - entry) * direction
                new_sl = pos["sl"]
                if cfg.break_even_at_r > 0 and profit_dist >= cfg.break_even_at_r * risk:
                    be = entry + direction * (cfg.break_even_buffer_pips * PIP)
                    new_sl = max(new_sl, be) if direction > 0 else min(new_sl, be)
                if (
                    cfg.trail_start_r > 0
                    and cfg.trail_atr_mult > 0
                    and not math.isnan(atrs[i])
                    and profit_dist >= cfg.trail_start_r * risk
                ):
                    trail = c - direction * cfg.trail_atr_mult * atrs[i]
                    new_sl = max(new_sl, trail) if direction > 0 else min(new_sl, trail)
                if direction > 0:
                    pos["sl"] = max(pos["sl"], new_sl)
                else:
                    pos["sl"] = min(pos["sl"], new_sl)
                continue

        if i == 0:
            current_day = ts.date()
            day_start_balance = balance
            trades_today = 0
            losses_today = 0

        if pos is not None or i + 1 >= n:
            continue

        if ts.date() != current_day:
            current_day = ts.date()
            day_start_balance = balance
            trades_today = 0
            losses_today = 0

        if trades_today >= cfg.max_trades_per_day:
            continue
        if losses_today >= cfg.max_losses_per_day:
            continue
        if day_start_balance > 0 and (balance - day_start_balance) / day_start_balance * 100.0 <= -cfg.max_daily_loss_pct:
            continue

        sig = int(sigs[i])
        if sig == 0:
            continue

        entry_ts = idx[i + 1]
        if not is_entry_time(entry_ts, cfg):
            continue
        if idx[i + 1].weekday() > 4:
            continue
        if cfg.close_on_friday and idx[i + 1].weekday() == 4 and idx[i + 1].hour >= cfg.friday_close:
            continue

        atr_val = atrs[i]
        if math.isnan(atr_val) or atr_val <= 0:
            continue
        entry_price = opens[i + 1]
        raw_risk_dist = cfg.sl_atr_mult * atr_val
        risk_dist = max(cfg.min_sl_pips * PIP, min(cfg.max_sl_pips * PIP, raw_risk_dist))
        sl = entry_price - sig * risk_dist
        tp = entry_price + sig * cfg.tp_r_multiple * risk_dist

        if use_lot_rounding:
            sl_pips = risk_dist / PIP
            size = position_size(balance, sl_pips, cfg)
            if not size["ok"]:
                skipped += 1
                continue
            lots = size["lots"]
            risk_usd = size["risk_usd"]
        else:
            lots = 0.0
            risk_usd = balance * cfg.risk_pct / 100.0

        pos = {
            "dir": sig,
            "entry": entry_price,
            "sl": sl,
            "tp": tp,
            "sl_initial": sl,
            "tp_initial": tp,
            "risk_dist": risk_dist,
            "entry_time": entry_ts,
            "entry_bar": i + 1,
            "lots": lots,
            "risk_usd": risk_usd,
            "use_rounding": use_lot_rounding,
        }
        trades_today += 1

    if not trades:
        stats = _empty_stats(cfg, "")
        stats["skipped_signals"] = skipped
        return {"trades": [], "stats": stats, "equity_curve": []}

    trades_df = pd.DataFrame(trades)
    eq_balances = np.array([initial_balance] + [t["balance"] for t in trades], dtype=float)
    roll_max = np.maximum.accumulate(eq_balances)
    dd_series = (eq_balances - roll_max) / roll_max
    max_dd = max(max_dd, float(-dd_series.min()))
    max_dd_usd = max(max_dd_usd, float((roll_max - eq_balances).max()))

    wins = [t for t in trades if t["pnl_usd"] > 0]
    losses = [t for t in trades if t["pnl_usd"] <= 0]
    gross_profit = sum(t["pnl_usd"] for t in wins)
    gross_loss = -sum(t["pnl_usd"] for t in losses)
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else (float("inf") if gross_profit > 0 else 0.0)

    span_days = max((df.index[-1] - df.index[0]).days, 1)
    weeks = span_days / 7.0

    # Série de pertes consécutives
    max_consec_losses = 0
    cur_losses = 0
    for t in trades:
        if t["pnl_usd"] < 0:
            cur_losses += 1
            max_consec_losses = max(max_consec_losses, cur_losses)
        else:
            cur_losses = 0

    stats: dict[str, Any] = {
        "initial_balance": round(float(initial_balance), 2),
        "final_balance": round(float(balance), 2),
        "total_return_pct": round(float((balance / initial_balance - 1.0) * 100.0), 2),
        "total_pnl_usd": round(float(balance - initial_balance), 2),
        "trades": len(trades),
        "trades_per_week": round(len(trades) / weeks, 2) if weeks > 0 else 0.0,
        "win_rate_pct": round(len(wins) / len(trades) * 100.0, 1),
        "avg_r": round(float(trades_df["r_multiple"].mean()), 3),
        "expectancy_usd": round(float(np.mean([t["pnl_usd"] for t in trades])), 4),
        "profit_factor": round(float(profit_factor), 2) if math.isfinite(profit_factor) else None,
        "max_drawdown_pct": round(float(max_dd * 100.0), 2),
        "max_drawdown_usd": round(float(max_dd_usd), 2),
        "avg_bars_held": round(float(trades_df["bars_held"].mean()), 1),
        "avg_sl_pips": round(float(trades_df["sl_pips"].mean()), 1),
        "max_consecutive_losses": int(max_consec_losses),
        "best_trade_r": round(float(trades_df["r_multiple"].max()), 2),
        "worst_trade_r": round(float(trades_df["r_multiple"].min()), 2),
        "period_start": df.index[0].isoformat(),
        "period_end": df.index[-1].isoformat(),
        "spread_pips": cfg.spread_pips,
        "slip_pips": cfg.slip_pips,
        "risk_pct": cfg.risk_pct,
        "source": "",
        "skipped_signals": skipped,
        "avg_win_r": round(float(np.mean([t["r_multiple"] for t in wins])), 2) if wins else 0.0,
        "avg_loss_r": round(float(np.mean([t["r_multiple"] for t in losses])), 2) if losses else 0.0,
    }

    # Panneaux d'analyse
    yearly: dict[str, dict[str, Any]] = {}
    for year in sorted({t["exit_time"][:4] for t in trades}):
        subset = [t for t in trades if t["exit_time"][:4] == year]
        w = sum(1 for t in subset if t["pnl_usd"] > 0)
        pnl = sum(t["pnl_usd"] for t in subset)
        start_bal = subset[0]["balance"] - subset[0]["pnl_usd"]
        yearly[year] = {
            "trades": len(subset), "win_rate_pct": round(w / len(subset) * 100.0, 1),
            "pnl_usd": round(float(pnl), 2),
            "return_pct": round(float(pnl / start_bal * 100.0), 2) if start_bal else 0.0,
            "r_total": round(float(sum(t["r_multiple"] for t in subset)), 2),
        }

    by_side: dict[str, dict[str, Any]] = {}
    for side in ("BUY", "SELL"):
        subset = [t for t in trades if t["side"] == side]
        if not subset:
            continue
        w = sum(1 for t in subset if t["pnl_usd"] > 0)
        by_side[side] = {
            "trades": len(subset), "win_rate_pct": round(w / len(subset) * 100.0, 1),
            "avg_r": round(float(np.mean([t["r_multiple"] for t in subset])), 3),
            "pnl_usd": round(sum(t["pnl_usd"] for t in subset), 2),
        }

    by_reason: dict[str, dict[str, Any]] = {}
    labels = {"tp": "Take profit", "sl": "Stop loss", "friday_close": "Clôture vendredi", "week_end": "Clôture week-end"}
    for reason in ("tp", "sl", "friday_close", "week_end"):
        subset = [t for t in trades if t["reason"] == reason]
        if not subset:
            continue
        by_reason[reason] = {
            "label": labels[reason], "trades": len(subset),
            "avg_r": round(float(np.mean([t["r_multiple"] for t in subset])), 2),
            "pnl_usd": round(sum(t["pnl_usd"] for t in subset), 2),
        }

    trades_df_sorted = sorted(trades, key=lambda t: t["id"], reverse=True)
    equity = [{"time": df.index[0].isoformat(), "balance": round(float(initial_balance), 4), "trade_id": 0}] + equity_curve

    return {
        "trades": trades_df_sorted,
        "stats": stats,
        "equity_curve": equity,
        "yearly": yearly,
        "by_side": by_side,
        "by_reason": by_reason,
    }


def _monte_carlo(trades: list[dict[str, Any]], cfg: StrategyConfig, paths: int = 2000, seed: int = 42) -> dict[str, Any]:
    if not trades:
        return {"paths": 0, "probability_profit_pct": 0.0, "median_return_pct": 0.0,
                "p5_return_pct": 0.0, "p95_return_pct": 0.0, "median_max_dd_pct": 0.0,
                "risk_of_ruin_pct": 0.0, "distribution": []}
    rng = np.random.default_rng(seed)
    rs = np.array([t["r_multiple"] for t in trades], dtype=float)
    risk = cfg.risk_pct / 100.0
    finals = np.zeros(paths, dtype=float)
    max_dds = np.zeros(paths, dtype=float)
    for p in range(paths):
        sample = rng.choice(rs, size=len(rs), replace=True)
        bal = 1.0
        peak = 1.0
        dd = 0.0
        for r in sample:
            bal *= (1.0 + risk * r)
            peak = max(peak, bal)
            dd = max(dd, (peak - bal) / peak)
            if bal <= 0:
                bal = 0.0
                dd = 1.0
                break
        finals[p] = (bal - 1.0) * 100.0
        max_dds[p] = dd * 100.0
    # Histogramme compact pour l'interface (24 bins)
    hist, edges = np.histogram(finals, bins=24)
    distribution = [
        {"x": round(float((edges[i] + edges[i + 1]) / 2), 2), "count": int(hist[i])}
        for i in range(len(hist))
    ]
    return {
        "paths": paths,
        "probability_profit_pct": round(float((finals > 0).mean() * 100.0), 1),
        "median_return_pct": round(float(np.median(finals)), 1),
        "p5_return_pct": round(float(np.percentile(finals, 5)), 1),
        "p95_return_pct": round(float(np.percentile(finals, 95)), 1),
        "median_max_dd_pct": round(float(np.median(max_dds)), 1),
        "risk_of_ruin_pct": round(float((finals <= -50).mean() * 100.0), 1),
        "distribution": distribution,
    }


def run_backtest(
    h1: pd.DataFrame,
    d1: pd.DataFrame,
    cfg: StrategyConfig = DEFAULT_CONFIG,
    *,
    use_lot_rounding: bool = True,
    include_sensitivity: bool = True,
    include_monte_carlo: bool = True,
    source: str = "",
) -> dict[str, Any]:
    """Exécute le backtest complet et renvoie un dictionnaire prêt pour l'API."""
    frame = add_signals(prepare_market_frame(h1, d1, cfg), cfg)
    result = _run_core(frame, cfg, use_lot_rounding=use_lot_rounding)
    result["stats"]["source"] = source
    result["stats"]["lot_rounding"] = use_lot_rounding
    result["config"] = {
        "initial_balance": cfg.initial_balance,
        "risk_pct": cfg.risk_pct,
        "spread_pips": cfg.spread_pips,
        "slip_pips": cfg.slip_pips,
        "sl_atr_mult": cfg.sl_atr_mult,
        "tp_r_multiple": cfg.tp_r_multiple,
    }
    if include_monte_carlo:
        result["monte_carlo"] = _monte_carlo(result["trades"], cfg)
    if include_sensitivity:
        sensitivity = []
        for spread in (0.8, 1.2, 1.8):
            alt_cfg = replace(cfg, spread_pips=spread)
            alt = _run_core(frame, alt_cfg, use_lot_rounding=use_lot_rounding)
            sensitivity.append({
                "spread_pips": spread,
                "slip_pips": cfg.slip_pips,
                "total_pips": round(spread + cfg.slip_pips, 1),
                "trades": alt["stats"]["trades"],
                "total_return_pct": float(alt["stats"]["total_return_pct"]),
                "profit_factor": float(alt["stats"]["profit_factor"]) if alt["stats"]["profit_factor"] is not None else None,
                "max_drawdown_pct": float(alt["stats"]["max_drawdown_pct"]),
            })
        result["sensitivity"] = sensitivity
    return result
