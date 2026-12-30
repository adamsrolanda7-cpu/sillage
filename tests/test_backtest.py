"""Tests du backtest déterministe (données embarquées, résultats de référence)."""
from __future__ import annotations

from dataclasses import replace

import pytest

from sillage.backtest import _monte_carlo, run_backtest
from sillage.market_data import MarketDataService
from sillage.strategy import DEFAULT_CONFIG


@pytest.fixture(scope="module")
def frames():
    h1, d1, source, _ = MarketDataService(offline=True).frames()
    assert source == "bundled"
    return h1, d1, source


@pytest.fixture(scope="module")
def baseline(frames):
    h1, d1, source = frames
    return run_backtest(h1, d1, DEFAULT_CONFIG, source=source)


def variant(frames, **overrides):
    h1, d1, _ = frames
    cfg = replace(DEFAULT_CONFIG, **overrides)
    return run_backtest(
        h1, d1, cfg, include_sensitivity=False, include_monte_carlo=False,
    )


def test_baseline_matches_reference(baseline):
    s = baseline["stats"]
    assert s["initial_balance"] == 20.0
    assert s["final_balance"] == 21.76
    assert s["total_pnl_usd"] == 1.76
    assert s["total_return_pct"] == 8.78
    assert s["trades"] == 74
    assert s["win_rate_pct"] == 41.9
    assert s["profit_factor"] == 1.22
    assert s["max_drawdown_pct"] == 13.88
    assert s["max_drawdown_usd"] == 3.0
    assert s["max_consecutive_losses"] == 8
    assert s["avg_r"] == 0.115
    assert s["expectancy_usd"] == 0.0237
    assert s["skipped_signals"] == 0
    assert s["trades_per_week"] == 0.51
    assert s["period_start"].startswith("2024-03-05")
    assert s["period_end"].startswith("2026-12-21")
    assert s["source"] == "bundled"
    assert s["lot_rounding"] is True
    assert s["spread_pips"] == 1.2
    assert s["slip_pips"] == 0.2
    assert len(baseline["trades"]) == 74
    assert baseline["config"]["initial_balance"] == 20.0


def test_equity_curve_yearly_side_and_exit_breakdown(baseline):
    curve = baseline["equity_curve"]
    assert len(curve) == 75
    assert curve[0]["balance"] == 20.0
    assert curve[-1]["balance"] == 21.7564
    assert curve[-1]["trade_id"] == 74

    yearly = baseline["yearly"]
    assert set(yearly) == {"2024", "2025", "2026"}
    assert yearly["2024"]["trades"] == 21
    assert yearly["2024"]["pnl_usd"] == 0.71
    assert yearly["2025"]["trades"] == 23
    assert yearly["2025"]["pnl_usd"] == -1.55
    assert yearly["2026"]["trades"] == 30
    assert yearly["2026"]["pnl_usd"] == 2.59

    by_side = baseline["by_side"]
    assert by_side["BUY"]["trades"] == 40
    assert by_side["BUY"]["pnl_usd"] == -2.32
    assert by_side["SELL"]["trades"] == 34
    assert by_side["SELL"]["pnl_usd"] == 4.08

    by_reason = baseline["by_reason"]
    assert set(by_reason) == {"tp", "sl", "friday_close"}
    assert by_reason["tp"]["trades"] == 25
    assert by_reason["tp"]["pnl_usd"] == 9.31
    assert by_reason["sl"]["trades"] == 46
    assert by_reason["sl"]["pnl_usd"] == -7.85
    assert by_reason["friday_close"]["trades"] == 3
    assert by_reason["friday_close"]["pnl_usd"] == 0.29
    assert sum(v["trades"] for v in by_reason.values()) == 74


def test_trade_records_are_consistent(baseline):
    trades = baseline["trades"]
    # L'API renvoie les trades du plus récent au plus ancien (affichage).
    ids = [t["id"] for t in trades]
    assert ids == sorted(ids, reverse=True)
    for t in trades:
        assert t["side"] in ("BUY", "SELL")
        assert t["lots"] > 0
        assert t["pnl_usd"] is not None
        assert t["exit_time"] >= t["entry_time"]
        assert t["reason"] in ("tp", "sl", "friday_close", "week_end")
    # Aucun chevauchement : une seule position à la fois (ordre chronologique).
    chronological = sorted(trades, key=lambda t: t["id"])
    for prev, nxt in zip(chronological, chronological[1:]):
        assert nxt["entry_time"] >= prev["exit_time"]
    assert round(sum(t["pnl_usd"] for t in trades), 2) == 1.76


def test_sensitivity_to_spreads(baseline):
    sens = baseline["sensitivity"]
    assert [row["spread_pips"] for row in sens] == [0.8, 1.2, 1.8]
    assert [row["total_pips"] for row in sens] == [1.0, 1.4, 2.0]
    assert [row["trades"] for row in sens] == [74, 74, 74]
    assert [round(row["total_return_pct"], 2) for row in sens] == [10.6, 8.78, 5.55]
    assert [row["profit_factor"] for row in sens] == [1.27, 1.22, 1.13]
    assert [round(row["max_drawdown_pct"], 2) for row in sens] == [13.39, 13.88, 14.92]


def test_monte_carlo_reference(baseline):
    mc = baseline["monte_carlo"]
    assert mc["paths"] == 2000
    assert mc["probability_profit_pct"] == 74.7
    assert mc["median_return_pct"] == 8.0
    assert mc["p5_return_pct"] == -11.0
    assert mc["p95_return_pct"] == 30.3
    assert mc["median_max_dd_pct"] == 8.8
    assert mc["risk_of_ruin_pct"] == 0.0
    dist = mc["distribution"]
    assert len(dist) == 24
    assert sum(bin_["count"] for bin_ in dist) == 2000
    assert all(bin_["count"] >= 0 for bin_ in dist)


def test_monte_carlo_empty_trades():
    mc = _monte_carlo([], DEFAULT_CONFIG)
    assert mc["paths"] == 0
    assert mc["distribution"] == []
    assert mc["probability_profit_pct"] == 0.0


def test_no_lot_rounding_variants(frames):
    h1, d1, _ = frames
    big = run_backtest(
        h1, d1, replace(DEFAULT_CONFIG, initial_balance=3300.0),
        use_lot_rounding=False, include_sensitivity=False, include_monte_carlo=False,
    )
    s = big["stats"]
    assert s["final_balance"] == 3569.62
    assert s["total_return_pct"] == 8.17
    assert s["trades"] == 74
    assert s["win_rate_pct"] == 41.9
    assert s["profit_factor"] == 1.19
    assert s["max_drawdown_pct"] == 14.76
    assert s["lot_rounding"] is False

    small = run_backtest(
        h1, d1, DEFAULT_CONFIG,
        use_lot_rounding=False, include_sensitivity=False, include_monte_carlo=False,
    )
    s2 = small["stats"]
    assert s2["final_balance"] == 21.63
    assert s2["total_return_pct"] == 8.17
    assert s2["trades"] == 74
    assert s2["win_rate_pct"] == 41.9
    assert s2["profit_factor"] == 1.19


@pytest.mark.parametrize(
    "overrides, expected",
    [
        ({"tp_r_multiple": 1.5}, {"final_balance": 21.36, "total_return_pct": 6.78, "trades": 74, "win_rate_pct": 47.3, "profit_factor": 1.17, "max_drawdown_pct": 12.74}),
        ({"tp_r_multiple": 2.5}, {"final_balance": 21.62, "total_return_pct": 8.09, "trades": 74, "win_rate_pct": 40.5, "profit_factor": 1.2, "max_drawdown_pct": 14.08}),
        ({"tp_r_multiple": 3.0}, {"final_balance": 22.28, "total_return_pct": 11.41, "trades": 74, "win_rate_pct": 40.5, "profit_factor": 1.27, "max_drawdown_pct": 13.71}),
        ({"sl_atr_mult": 1.2}, {"final_balance": 19.75, "total_return_pct": -1.27, "trades": 75, "win_rate_pct": 37.3, "profit_factor": 0.97, "max_drawdown_pct": 18.8}),
        ({"sl_atr_mult": 2.0}, {"final_balance": 20.01, "total_return_pct": 0.04, "trades": 72, "win_rate_pct": 40.3, "profit_factor": 1.0, "max_drawdown_pct": 14.09}),
        ({"rsi_pullback_low": 35.0, "rsi_pullback_high": 65.0}, {"final_balance": 19.74, "total_return_pct": -1.28, "trades": 30, "win_rate_pct": 40.0, "profit_factor": 0.93, "max_drawdown_pct": 7.95}),
        ({"rsi_pullback_low": 45.0, "rsi_pullback_high": 55.0}, {"final_balance": 19.37, "total_return_pct": -3.16, "trades": 159, "win_rate_pct": 35.2, "profit_factor": 0.96, "max_drawdown_pct": 26.72}),
        ({"use_d1_filter": False}, {"final_balance": 21.85, "total_return_pct": 9.25, "trades": 111, "win_rate_pct": 38.7, "profit_factor": 1.15, "max_drawdown_pct": 18.42}),
    ],
)
def test_strategy_variants_confirm_baseline(frames, overrides, expected):
    stats = variant(frames, **overrides)["stats"]
    for key, value in expected.items():
        assert stats[key] == value, f"{key}: {stats[key]} != {value}"


def test_backtest_is_deterministic(frames):
    h1, d1, _ = frames
    a = run_backtest(h1, d1, include_sensitivity=False, include_monte_carlo=False)
    b = run_backtest(h1, d1, include_sensitivity=False, include_monte_carlo=False)
    assert a["stats"] == b["stats"]
    assert a["trades"] == b["trades"]
    assert a["equity_curve"] == b["equity_curve"]
