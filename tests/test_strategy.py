"""Tests du moteur de stratégie déterministe (source de vérité unique)."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from sillage.strategy import (
    DEFAULT_CONFIG,
    build_plan_from_setup,
    check_risk,
    config_public,
    is_entry_time,
    margin_required,
    pips_from_price,
    position_size,
    session_status,
    signal_from_values,
)


def utc(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=timezone.utc)


ALL_RISK_KEYS = {
    "geometry", "rr", "sl_bounds", "lot", "risk_cap", "margin", "spread",
    "session", "one_position", "daily_trades", "daily_losses", "daily_loss",
    "confidence",
}


def baseline_plan():
    return build_plan_from_setup(
        side="SELL", entry=1.07, atr_price=0.00115, balance=20.0,
        confidence=78.0, now=utc(2026, 12, 30, 10, 0),
    )


# ---------------------------------------------------------------------------
# Taille de position, marge, pips
# ---------------------------------------------------------------------------

def test_position_size_reference_eurusd():
    size = position_size(20.0, 17.3)
    assert size["ok"] is True
    assert size["lots"] == 0.11
    assert size["risk_budget_usd"] == 0.2
    assert size["risk_usd"] == 0.1903
    assert size["risk_pct"] == 0.952
    assert size["loss_per_lot_usd"] == 1.73
    assert size["reason"] == ""


def test_position_size_rounds_down_to_lot_step():
    # 0,2 $ / (17,25 × 0,10) = 0,1159 lot → arrondi vers le bas à 0,11.
    size = position_size(20.0, 17.25)
    assert size["lots"] == 0.11
    assert size["risk_usd"] == 0.1898
    assert size["risk_pct"] <= 1.0


def test_position_size_rejects_min_lot_too_risky():
    size = position_size(20.0, 300.0)
    assert size["ok"] is False
    assert size["lots"] == 0.0
    assert size["risk_usd"] == 0.0
    assert "Lot minimum" in size["reason"]


def test_position_size_caps_max_lot_and_respects_risk_override():
    capped = position_size(100_000.0, 8.0)
    assert capped["lots"] == DEFAULT_CONFIG.max_lot
    assert capped["ok"] is True

    larger = position_size(20.0, 17.3, risk_pct=2.0)
    assert larger["lots"] == 0.23
    assert larger["risk_usd"] == 0.3979
    assert larger["risk_pct"] == 1.99


def test_margin_and_pips_helpers():
    assert margin_required(0.11, 1.07) == 0.2354
    assert margin_required(0.11, 1.07, DEFAULT_CONFIG) <= 20.0 * 0.20
    assert pips_from_price(0.00173) == 17.3
    assert pips_from_price(-0.00173) == 17.3


# ---------------------------------------------------------------------------
# Session (UTC / Abidjan)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "moment, expected_open, label_part",
    [
        (utc(2026, 12, 28, 6, 59), False, "Avant Londres"),       # lundi
        (utc(2026, 12, 28, 7, 0), True, "Session"),
        (utc(2026, 12, 28, 16, 59), True, "Session"),
        (utc(2026, 12, 28, 17, 0), False, "Après la session"),
        (utc(2026, 1, 2, 14, 59), True, "Session"),               # vendredi
        (utc(2026, 1, 2, 15, 0), False, "Vendredi"),
        (utc(2026, 1, 2, 16, 30), False, "Vendredi"),
        (utc(2026, 1, 3, 10, 0), False, "Week-end"),              # samedi
        (utc(2026, 1, 4, 12, 0), False, "Week-end"),              # dimanche
    ],
)
def test_session_status_boundaries(moment, expected_open, label_part):
    status = session_status(moment)
    assert status["is_open"] is expected_open
    assert label_part in status["label"]
    assert status["window"] == "07h–17h UTC"
    assert status["friday_last_entry"] == "15h UTC"
    assert status["friday_close"] == "20h UTC"
    assert "Abidjan" in status["abidjan_note"]
    assert is_entry_time(pytest.importorskip("pandas").Timestamp(moment)) is expected_open


def test_session_status_naive_datetime_is_treated_as_utc():
    status = session_status(datetime(2026, 12, 30, 10, 0))
    assert status["is_open"] is True
    assert status["utc_hour"] == 10
    assert status["weekday"] == 2


# ---------------------------------------------------------------------------
# Signal déterministe
# ---------------------------------------------------------------------------

def test_signal_from_values_buy_and_sell():
    buy = signal_from_values(
        close=1.08, ema_fast=1.075, ema_slow=1.07,
        d1_close=1.10, d1_ema=1.05,
        rsi_prev=39.0, rsi_now=52.0, rsi_lookback_min=35.0, rsi_lookback_max=55.0,
    )
    assert buy == 1
    sell = signal_from_values(
        close=1.06, ema_fast=1.065, ema_slow=1.07,
        d1_close=1.00, d1_ema=1.05,
        rsi_prev=61.0, rsi_now=48.0, rsi_lookback_min=45.0, rsi_lookback_max=65.0,
    )
    assert sell == -1


def test_signal_from_values_filters_work():
    base = dict(
        close=1.08, ema_fast=1.075, ema_slow=1.07,
        d1_close=1.10, d1_ema=1.05,
        rsi_prev=39.0, rsi_now=52.0, rsi_lookback_min=35.0, rsi_lookback_max=55.0,
    )
    # Conflit D1 : aucun achat.
    assert signal_from_values(**{**base, "d1_close": 1.00, "d1_ema": 1.05}) == 0
    # Sans filtre D1, le même setup redevient valide.
    from dataclasses import replace

    no_d1 = replace(DEFAULT_CONFIG, use_d1_filter=False)
    assert signal_from_values(**{**base, "d1_close": None, "d1_ema": None}, cfg=no_d1) == 1
    # Pas de repli RSI sous 40 : refusé.
    assert signal_from_values(**{**base, "rsi_lookback_min": 42.0}) == 0
    # Le RSI n'a pas repassé 50 à la hausse : refusé.
    assert signal_from_values(**{**base, "rsi_prev": 51.0, "rsi_now": 56.0}) == 0
    # Tendance H1 fausse : refusé.
    assert signal_from_values(**{**base, "ema_fast": 1.06, "ema_slow": 1.07}) == 0
    # NaN : refusé sans exception.
    assert signal_from_values(**{**base, "close": float("nan")}) == 0


# ---------------------------------------------------------------------------
# Risk gate
# ---------------------------------------------------------------------------

def test_check_risk_baseline_13_checks_pass():
    risk = check_risk(
        side="SELL", entry=1.07, sl=1.07173, tp=1.06655, balance=20.0,
        session_open=True, spread_pips=1.2, confidence=83.0,
    )
    assert risk["decision"] == "approved"
    assert risk["blocking"] == []
    assert risk["warnings"] == []
    assert len(risk["checks"]) == 13
    assert {c["key"] for c in risk["checks"]} == ALL_RISK_KEYS
    assert all(c["status"] == "pass" for c in risk["checks"])
    assert risk["volume"] == 0.11
    assert risk["sl_pips"] == pytest.approx(17.3)
    assert risk["tp_pips"] == pytest.approx(34.5)
    assert risk["rr"] == pytest.approx(1.99, abs=0.01)
    assert risk["risk_usd"] == 0.1903
    assert risk["risk_budget_usd"] == 0.2
    assert risk["risk_pct_actual"] == 0.952
    assert risk["margin_usd"] == 0.2354
    assert risk["margin_pct"] == 1.18


def test_check_risk_without_confidence_has_12_checks():
    risk = check_risk(
        side="SELL", entry=1.07, sl=1.07173, tp=1.06655, balance=20.0,
        session_open=True,
    )
    assert len(risk["checks"]) == 12
    assert "confidence" not in {c["key"] for c in risk["checks"]}
    assert risk["decision"] == "approved"


BASE_RISK = dict(
    side="SELL", entry=1.07, sl=1.07173, tp=1.06655, balance=20.0,
    session_open=True, spread_pips=1.2, confidence=83.0,
)


@pytest.mark.parametrize(
    "overrides, failing_key",
    [
        ({"session_open": False}, "session"),
        ({"open_positions": 1}, "one_position"),
        ({"trades_today": 2}, "daily_trades"),
        ({"losses_today": 2}, "daily_losses"),
        ({"daily_pnl_pct": -3.01}, "daily_loss"),
        ({"spread_pips": 3.0}, "spread"),
        ({"confidence": 40.0}, "confidence"),
        ({"balance": 1.0}, "lot"),
        ({"entry": 1.071, "sl": 1.070, "tp": 1.072}, "geometry"),
        ({"entry": 1.07, "sl": 1.0705, "tp": 1.069}, "sl_bounds"),
        ({"tp": 1.0685}, "rr"),
    ],
)
def test_check_risk_blocks_on_single_failure(overrides, failing_key):
    risk = check_risk(**{**BASE_RISK, **overrides})
    failing = {c["key"] for c in risk["checks"] if c["status"] == "fail"}
    assert failing_key in failing
    assert risk["decision"] == "blocked"
    assert failing_key in {c["key"] for c in risk["blocking"]}


def test_check_risk_small_balance_flags_lot_and_risk_cap():
    risk = check_risk(**{**BASE_RISK, "balance": 1.0})
    failing = {c["key"] for c in risk["checks"] if c["status"] == "fail"}
    assert {"lot", "risk_cap"} <= failing
    assert risk["volume"] == 0.0
    assert risk["decision"] == "blocked"


def test_check_risk_outside_session_warn_only_when_allowed():
    risk = check_risk(**{**BASE_RISK, "session_open": False}, allow_outside_session=True)
    session = next(c for c in risk["checks"] if c["key"] == "session")
    assert session["status"] == "warn"
    assert risk["decision"] == "approved"
    assert risk["blocking"] == []
    assert [c["key"] for c in risk["warnings"]] == ["session"]


# ---------------------------------------------------------------------------
# Construction de plan
# ---------------------------------------------------------------------------

def test_build_plan_sell_reference():
    plan = baseline_plan()
    assert plan["side"] == "SELL"
    assert plan["bias"] == "SELL"
    assert plan["entry"] == 1.07
    assert plan["sl"] == 1.07173
    assert plan["tp"] == 1.06655
    assert plan["sl_pips"] == 17.25
    assert plan["tp_pips"] == 34.5
    assert plan["rr"] == 2.0
    assert plan["atr_pips"] == 11.5
    assert plan["volume"] == 0.11
    assert plan["risk_usd"] == 0.1903
    assert plan["risk_pct_actual"] == 0.952
    assert plan["margin_usd"] == 0.2354
    assert plan["margin_pct"] == 1.18
    assert plan["confidence"] == 78.0
    assert plan["decision"] == "approved"
    assert plan["blocking"] == []
    assert len(plan["checks"]) == 13
    assert all(c["status"] == "pass" for c in plan["checks"])
    assert plan["session_open"] is True
    assert plan["source"] == "vision"
    assert [lv["key"] for lv in plan["levels"]] == ["entry", "sl", "tp"]
    assert [lv["price"] for lv in plan["levels"]] == [1.07, 1.07173, 1.06655]
    assert any("Niveaux déduits de la capture" in w for w in plan["warnings"])
    assert not any("Hors fenêtre" in w for w in plan["warnings"])


def test_build_plan_buy_direction_and_sl_clamping():
    buy = build_plan_from_setup(
        side="BUY", entry=1.08, atr_price=0.001, balance=20.0,
        confidence=70.0, now=utc(2026, 12, 30, 10, 0),
    )
    assert buy["side"] == "BUY"
    assert buy["sl_pips"] == 15.0
    assert buy["tp_pips"] == 30.0
    assert buy["sl"] == 1.0785
    assert buy["tp"] == 1.083

    tiny = build_plan_from_setup(
        side="SELL", entry=1.07, atr_price=0.0003, balance=20.0,
        confidence=70.0, now=utc(2026, 12, 30, 10, 0),
    )
    assert tiny["sl_pips"] == 8.0
    assert tiny["tp_pips"] == 16.0

    huge = build_plan_from_setup(
        side="SELL", entry=1.07, atr_price=0.01, balance=20.0,
        confidence=70.0, now=utc(2026, 12, 30, 10, 0),
    )
    assert huge["sl_pips"] == 38.0
    assert huge["tp_pips"] == 76.0


def test_build_plan_outside_session_and_custom_source():
    sunday = build_plan_from_setup(
        side="SELL", entry=1.07, atr_price=0.00115, balance=20.0,
        confidence=78.0, now=utc(2026, 12, 27, 10, 0), source="test",
    )
    assert sunday["session_open"] is False
    assert sunday["decision"] == "approved"  # hors session = avertissement seulement
    assert any("Hors fenêtre" in w for w in sunday["warnings"])
    assert not any("Niveaux déduits de la capture" in w for w in sunday["warnings"])
    session_check = next(c for c in sunday["checks"] if c["key"] == "session")
    assert session_check["status"] == "warn"


def test_config_public_exposes_strategy_without_secrets():
    cfg = config_public()
    assert cfg["symbol"] == "EURUSDm"
    assert cfg["display_symbol"] == "EUR/USD"
    assert cfg["timeframe"] == "H1"
    assert cfg["account_type"] == "Exness Standard Cent"
    assert cfg["initial_balance"] == 20.0
    assert cfg["risk_pct"] == 1.0
    assert cfg["max_daily_loss_pct"] == 3.0
    assert cfg["max_trades_per_day"] == 2
    assert cfg["max_losses_per_day"] == 2
    assert cfg["leverage"] == 500.0
    assert cfg["ema_fast"] == 50
    assert cfg["ema_slow"] == 200
    assert cfg["d1_ema"] == 200
    assert cfg["rsi_period"] == 14
    assert cfg["rsi_pullback_low"] == 40.0
    assert cfg["rsi_pullback_high"] == 60.0
    assert cfg["sl_atr_mult"] == 1.5
    assert cfg["tp_r_multiple"] == 2.0
    assert cfg["min_sl_pips"] == 8.0
    assert cfg["max_sl_pips"] == 38.0
    assert cfg["session_start"] == 7
    assert cfg["session_end"] == 17
    assert cfg["friday_last_entry"] == 15
    assert cfg["friday_close"] == 20
    assert cfg["spread_pips"] == 1.2
    assert cfg["slip_pips"] == 0.2
    assert cfg["pip_value_per_lot"] == 0.10
    assert cfg["contract_size"] == 1000.0
    assert cfg["lot_step"] == 0.01
    assert cfg["min_lot"] == 0.01
