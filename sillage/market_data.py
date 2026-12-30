"""Données de marché EUR/USD : snapshot Yahoo Finance + repli embarqué.

Le repli embarqué permet à l'application de fonctionner hors ligne (démo,
backtest, tests). Les données live sont mises en cache quelques minutes.
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pandas as pd

from .strategy import DEFAULT_CONFIG, StrategyConfig, add_signals, prepare_market_frame, session_status

PACKAGE_DIR = Path(__file__).resolve().parent
DATA_DIR = PACKAGE_DIR / "data"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/EURUSD=X?interval={interval}&range={range}"
CACHE_MAX_AGE_SECONDS = 300


def _cache_dir() -> Path:
    base = Path(os.environ.get("SILLAGE_DATA_DIR", str(Path.home() / ".local" / "share" / "sillage")))
    path = base / "cache"
    path.mkdir(parents=True, exist_ok=True)
    return path


def parse_yahoo(payload: dict[str, Any]) -> pd.DataFrame:
    result = payload["chart"]["result"][0]
    ts = result["timestamp"]
    q = result["indicators"]["quote"][0]
    df = pd.DataFrame(
        {
            "open": q["open"],
            "high": q["high"],
            "low": q["low"],
            "close": q["close"],
            "volume": q.get("volume", [None] * len(ts)),
        },
        index=pd.to_datetime(ts, unit="s", utc=True),
    )
    df = df.dropna(subset=["open", "high", "low", "close"])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    return df


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


class MarketDataService:
    def __init__(self, offline: bool | None = None) -> None:
        if offline is None:
            offline = os.environ.get("SILLAGE_OFFLINE", "").strip().lower() in {"1", "true", "yes"}
        self.offline = offline
        self._last_fetch_attempt = 0.0
        self._frames_cache: tuple[pd.DataFrame, pd.DataFrame, str, str] | None = None

    # -- chargement des données -------------------------------------------
    def _fetch_pair(self, interval: str, range_: str, cache_name: str) -> dict[str, Any] | None:
        if self.offline:
            return None
        cache_path = _cache_dir() / cache_name
        now = time.time()
        if cache_path.exists() and now - cache_path.stat().st_mtime < CACHE_MAX_AGE_SECONDS:
            try:
                return _load_json(cache_path)
            except Exception:
                pass
        if now - self._last_fetch_attempt < 15:
            return None
        self._last_fetch_attempt = now
        try:
            with httpx.Client(timeout=8.0, follow_redirects=True,
                              headers={"User-Agent": "Mozilla/5.0 Sillage/1.0"}) as client:
                resp = client.get(YAHOO_URL.format(interval=interval, range=range_))
                resp.raise_for_status()
                payload = resp.json()
                if payload.get("chart", {}).get("result"):
                    cache_path.write_text(json.dumps(payload), encoding="utf-8")
                    return payload
        except Exception:
            return None
        return None

    def frames(self, force_refresh: bool = False) -> tuple[pd.DataFrame, pd.DataFrame, str, str]:
        """Renvoie (h1, d1, source, as_of_iso)."""
        if self._frames_cache is not None and not force_refresh:
            cached_at = getattr(self, "_cache_time", 0.0)
            if time.time() - cached_at < 60:
                return self._frames_cache

        h1_payload = self._fetch_pair("1h", "730d", "eurusd_h1_live.json")
        d1_payload = self._fetch_pair("1d", "10y", "eurusd_d1_live.json")
        source = "live"
        if not h1_payload or not d1_payload:
            bundled_h1 = DATA_DIR / "eurusd_h1.json"
            bundled_d1 = DATA_DIR / "eurusd_d1.json"
            if h1_payload is None:
                h1_payload = _load_json(bundled_h1)
                source = "bundled"
            if d1_payload is None:
                d1_payload = _load_json(bundled_d1)
                source = "bundled" if source == "bundled" else "mixed"

        h1 = parse_yahoo(h1_payload)
        d1 = parse_yahoo(d1_payload)
        # Barres H1 alignées sur l'heure pleine uniquement
        h1 = h1[(h1.index.minute == 0) & (h1.index.second == 0)]
        if len(h1) > 1:
            last = h1.index[-1]
            # Une barre en cours (moins de 55 min après son ouverture) est retirée
            if (datetime.now(timezone.utc) - last.to_pydatetime()).total_seconds() < 55 * 60:
                h1 = h1.iloc[:-1]
        as_of = h1.index[-1].isoformat() if len(h1) else ""
        self._frames_cache = (h1, d1, source, as_of)
        self._cache_time = time.time()
        return self._frames_cache

    def snapshot(self, cfg: StrategyConfig = DEFAULT_CONFIG) -> dict[str, Any]:
        h1, d1, source, _ = self.frames()
        df = add_signals(prepare_market_frame(h1, d1, cfg), cfg)
        if df.empty:
            return {"error": "no_data"}
        last = df.iloc[-1]
        prev_close = float(df["close"].iloc[-2]) if len(df) > 1 else float(last["close"])
        price = float(last["close"])
        change_pct = (price / prev_close - 1.0) * 100.0 if prev_close else 0.0

        # Dernier signal exploitable (les signaux anciens ne sont plus actionnables)
        recent_signals = df[df["signal"] != 0].tail(1)
        last_signal = None
        if len(recent_signals):
            row = recent_signals.iloc[0]
            age_bars = len(df) - 1 - int(df.index.get_loc(row.name)) if row.name in df.index else 999
            last_signal = {
                "side": "BUY" if int(row["signal"]) > 0 else "SELL",
                "time": row.name.isoformat(),
                "age_bars": int(age_bars),
                "executable": bool(age_bars <= 1 and session_status(cfg=cfg)["is_open"]),
            }

        spark = df["close"].tail(64).tolist()
        ema_fast_spark = df["ema_fast"].tail(64).tolist()
        ema_slow_spark = df["ema_slow"].tail(64).tolist()

        d1_value = float(last.get("d1_close", float("nan"))) if pd.notna(last.get("d1_close", float("nan"))) else float("nan")
        d1_ema_value = float(last.get("d1_ema", float("nan"))) if pd.notna(last.get("d1_ema", float("nan"))) else float("nan")
        d1_bias = "neutral"
        if pd.notna(d1_value) and pd.notna(d1_ema_value):
            d1_bias = "bullish" if d1_value > d1_ema_value else "bearish"

        h1_bias = "neutral"
        if pd.notna(last["ema_fast"]) and pd.notna(last["ema_slow"]):
            if last["ema_fast"] > last["ema_slow"] and last["close"] > last["ema_slow"]:
                h1_bias = "bullish"
            elif last["ema_fast"] < last["ema_slow"] and last["close"] < last["ema_slow"]:
                h1_bias = "bearish"

        return {
            "symbol": cfg.display_symbol,
            "mt5_symbol": cfg.symbol,
            "timeframe": cfg.timeframe,
            "source": source,
            "source_label": "Yahoo Finance (live)" if source == "live" else "Données embarquées (démo)",
            "as_of": df.index[-1].isoformat(),
            "price": round(price, 5),
            "change_pct": round(change_pct, 3),
            "h1_bias": h1_bias,
            "d1_bias": d1_bias,
            "rsi": round(float(last["rsi"]), 2) if pd.notna(last["rsi"]) else None,
            "atr_pips": round(float(last["atr"]) / cfg.pip_size, 2) if pd.notna(last["atr"]) else None,
            "ema_fast": round(float(last["ema_fast"]), 5) if pd.notna(last["ema_fast"]) else None,
            "ema_slow": round(float(last["ema_slow"]), 5) if pd.notna(last["ema_slow"]) else None,
            "d1_close": round(d1_value, 5) if pd.notna(d1_value) else None,
            "d1_ema": round(d1_ema_value, 5) if pd.notna(d1_ema_value) else None,
            "signal": int(last["signal"]) if pd.notna(last["signal"]) else 0,
            "last_signal": last_signal,
            "session": session_status(cfg=cfg),
            "spark": [round(v, 5) for v in spark],
            "spark_ema_fast": [round(v, 5) if pd.notna(v) else None for v in ema_fast_spark],
            "spark_ema_slow": [round(v, 5) if pd.notna(v) else None for v in ema_slow_spark],
            "bars": int(len(df)),
        }


_market_service: MarketDataService | None = None


def get_market_service() -> MarketDataService:
    global _market_service
    if _market_service is None:
        _market_service = MarketDataService()
    return _market_service
