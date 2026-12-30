"""Tests de lecture de capture : OCR optionnel, extraction des bougies, échelle."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from PIL import Image

from sillage.chart_vision import (
    VisionError,
    _bar_to_prices,
    _extract_pair_timeframe,
    analyze_chart,
)
from sillage.strategy import DEFAULT_CONFIG

ROOT = Path(__file__).resolve().parents[1]
DEMO_CHART = ROOT / "sillage" / "static" / "img" / "demo-chart.png"


@pytest.fixture(scope="module")
def demo_image():
    with Image.open(DEMO_CHART) as img:
        return img.convert("RGB")


def test_analyze_demo_chart_with_manual_anchor(demo_image):
    result = analyze_chart(
        demo_image, manual_current_price=1.07, manual_amplitude_pips=60,
    )
    assert result["pair"] == "EUR/USD"
    assert result["timeframe"] == "H1"
    assert result["bars_detected"] == 110
    assert result["direction"] == "SELL"
    assert result["status"] == "valid"
    assert result["scale"]["source"] == "ocr+manuel"
    assert result["scale"]["a"] < 0  # l'axe Y descend quand le prix monte
    assert "manual_offset" in result["scale"]

    f = result["features"]
    assert f["close"] == 1.07
    assert f["trend"] == "bearish"
    assert f["visual_signal"] == -1
    assert f["rsi"] == pytest.approx(49.16, abs=0.05)
    assert f["rsi_prev"] == pytest.approx(57.27, abs=0.05)
    assert f["atr_pips"] == pytest.approx(11.49, abs=0.05)
    assert f["bars"] == 110
    assert f["pullback_bear"] is True
    assert result["confidence_vision"] == pytest.approx(78.0, abs=0.1)

    series = result["chart_series"]
    assert set(series) == {"close", "high", "low", "ema_fast", "ema_slow", "rsi"}
    assert len(series["close"]) == 110
    assert all(lo <= hi for lo, hi in zip(series["low"], series["high"]))
    assert series["close"][-1] == 1.07

    preview = result["preview_levels"]
    assert preview["entry"] == 1.07
    assert preview["sl"] > preview["entry"]  # vente : stop au-dessus
    assert preview["tp"] < preview["entry"]  # vente : cible en dessous
    assert preview["sl_pips"] == pytest.approx(1.5 * f["atr_pips"], abs=0.1)

    overlay = result["overlay"]
    assert isinstance(overlay["entry"], float)
    assert 0.0 <= overlay["entry"] <= 100.0
    assert overlay["plot_top_pct"] < overlay["plot_bottom_pct"]
    assert result["ocr_available"] in (True, False)
    assert isinstance(result["warnings"], list)


def test_analyze_demo_chart_with_live_price_uses_ocr_scale(demo_image):
    result = analyze_chart(demo_image, live_price=1.07021)
    assert result["scale"]["source"] == "ocr"
    assert result["direction"] == "SELL"
    assert result["features"]["close"] == 1.07
    assert result["features"]["atr_pips"] == pytest.approx(11.49, abs=0.05)


def test_manual_price_anchor_shifts_prices(demo_image):
    result = analyze_chart(demo_image, manual_current_price=1.2, manual_amplitude_pips=60)
    assert result["scale"]["source"] == "ocr+manuel"
    assert result["features"]["close"] == 1.2
    assert result["scale"]["manual_offset"] == pytest.approx(0.13, abs=0.001)
    # Un décalage vertical uniforme ne change ni la volatilité ni le signal.
    assert result["features"]["atr_pips"] == pytest.approx(11.49, abs=0.05)
    assert result["direction"] == "SELL"


def test_estimation_scale_without_ocr_uses_manual_anchor_and_amplitude():
    bars = pd.DataFrame({
        "y_open": [10.0, 15.0, 20.0],
        "y_close": [15.0, 20.0, 30.0],
        "y_high": [5.0, 10.0, 15.0],
        "y_low": [20.0, 25.0, 35.0],
    })
    prices, info = _bar_to_prices(
        bars, None, manual_current_price=1.1, manual_amplitude_pips=40.0,
        live_price=None, cfg=DEFAULT_CONFIG,
    )
    assert info["source"] == "estimation"
    assert info["anchor"] == 1.1
    assert info["amplitude_pips"] == 40.0
    assert prices["close"].iloc[-1] == pytest.approx(1.1)
    span_pips = (prices["high"].max() - prices["low"].min()) / DEFAULT_CONFIG.pip_size
    assert span_pips == pytest.approx(40.0, abs=1e-6)
    assert (prices["high"] >= prices[["open", "close"]].max(axis=1)).all()
    assert (prices["low"] <= prices[["open", "close"]].min(axis=1)).all()


def test_blank_chart_is_rejected(monkeypatch):
    blank = Image.new("RGB", (900, 560), (248, 248, 248))
    monkeypatch.setattr("sillage.chart_vision._ocr_tokens", lambda image: ([], ""))
    with pytest.raises(VisionError):
        analyze_chart(blank)


def test_too_small_image_is_rejected():
    with pytest.raises(VisionError, match="trop petite"):
        analyze_chart(Image.new("RGB", (120, 120)))


@pytest.mark.parametrize(
    "text, pair, timeframe",
    [
        ("EURUSD H1", "EUR/USD", "H1"),
        ("EUR/USD · 1H", "EUR/USD", "H1"),
        ("XAUUSD 15m", "XAU/USD", "M15"),
        ("GBPJPY 4H", "GBP/JPY", "H4"),
        ("USDCAD 1D", "USD/CAD", "D1"),
        ("", "EUR/USD", "H1"),
        ("EURUSD 30M", "EUR/USD", "M30"),
    ],
)
def test_extract_pair_and_timeframe_from_ocr_text(text, pair, timeframe):
    assert _extract_pair_timeframe(text) == (pair, timeframe)
