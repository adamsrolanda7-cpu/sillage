#!/usr/bin/env python3
"""Génère la capture de démonstration SILLAGE à partir des données H1 embarquées.

Le rendu imite une capture de plateforme de trading (fond sombre, bougies,
axes de prix) pour tester réellement la chaîne de vision par ordinateur.
Usage : python3 tools/make_demo_chart.py [--bars 110] [--out chemin.png]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sillage.market_data import MarketDataService  # noqa: E402
from sillage.strategy import DEFAULT_CONFIG, add_signals, prepare_market_frame  # noqa: E402

W, H = 1600, 1000
BG = (13, 18, 25)
PANEL = (16, 22, 30)
GRID = (31, 41, 53)
TEXT = (214, 222, 232)
MUTED = (125, 140, 158)
GREEN = (43, 212, 164)
RED = (240, 122, 106)
GOLD = (229, 179, 107)
BLUE = (124, 168, 255)

FONT_DIR = ROOT / "sillage" / "static" / "fonts"


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "Manrope-700.ttf" if bold else "Manrope-500.ttf"
    return ImageFont.truetype(str(FONT_DIR / name), size)


def make_demo_chart(out_path: Path, bars: int = 110) -> dict:
    h1, d1, _, _ = MarketDataService(offline=True).frames()
    cfg = DEFAULT_CONFIG
    df = add_signals(prepare_market_frame(h1, d1, cfg), cfg)
    signals = df[df["signal"] != 0]
    target = signals.index[-1]
    end = int(df.index.get_loc(target))
    start = max(0, end - bars + 1)
    view = df.iloc[start:end + 1].copy()
    signal_side = "SELL" if int(df.loc[target, "signal"]) < 0 else "BUY"

    left, right, top, bottom = 46, W - 156, 112, H - 78
    plot_w, plot_h = right - left, bottom - top

    lows = view["low"].to_numpy(dtype=float)
    highs = view["high"].to_numpy(dtype=float)
    ema_f = view["ema_fast"].to_numpy(dtype=float)
    ema_s = view["ema_slow"].to_numpy(dtype=float)
    p_min = float(np.nanmin([lows.min(), np.nanmin(ema_f), np.nanmin(ema_s)]))
    p_max = float(np.nanmax([highs.max(), np.nanmax(ema_f), np.nanmax(ema_s)]))
    pad = max(0.00035, (p_max - p_min) * 0.10)
    p_min -= pad
    p_max += pad

    def y_of(price: float) -> float:
        return top + (p_max - price) / (p_max - p_min) * plot_h

    def x_of(i: int) -> float:
        return left + (i + 0.5) / len(view) * plot_w

    img = Image.new("RGB", (W, H), BG)
    draw = ImageDraw.Draw(img)

    # Panneau principal
    draw.rounded_rectangle([left - 18, top - 18, right + 146, bottom + 24], radius=18, fill=PANEL)

    # En-tête façon plateforme
    draw.text((left, 28), "EUR/USD", fill=TEXT, font=font(34, bold=True))
    draw.text((left + 195, 36), "· 1H · Exness", fill=MUTED, font=font(25))
    draw.text((left, 76), f"O {view['open'].iloc[-1]:.5f}   H {view['high'].iloc[-1]:.5f}   "
                          f"L {view['low'].iloc[-1]:.5f}   C {view['close'].iloc[-1]:.5f}",
              fill=MUTED, font=font(17))
    draw.text((right + 4, 38), "SILLAGE / DEMO", fill=(92, 106, 122), font=font(15, bold=True))

    # Grille horizontale + labels de prix (lisibles par OCR)
    price_step = 0.0002
    first = round(p_min / price_step) * price_step
    levels = []
    p = first
    while p <= p_max:
        if p >= p_min:
            levels.append(round(p, 5))
        p += price_step
    # Limiter à ~9 labels lisibles
    if len(levels) > 9:
        levels = levels[:: max(1, len(levels) // 8)]
    for lv in levels:
        y = y_of(lv)
        draw.line([left, y, right, y], fill=GRID, width=1)
        label = f"{lv:.5f}"
        fnt = font(21)
        bbox = draw.textbbox((0, 0), label, font=fnt)
        draw.text((right + 18, y - (bbox[3] - bbox[1]) / 2 - 2), label, fill=(186, 197, 210), font=fnt)
        draw.line([right, y, right + 10, y], fill=(80, 96, 112), width=2)

    # Grille verticale légère
    step_x = max(1, len(view) // 8)
    for i in range(0, len(view), step_x):
        x = x_of(i)
        draw.line([x, top, x, bottom], fill=(23, 31, 41), width=1)
        ts = view.index[i]
        draw.text((x - 26, bottom + 30), ts.strftime("%d %b"), fill=(112, 126, 142), font=font(16))

    # Bougies
    n = len(view)
    slot = plot_w / n
    body_w = max(5, int(slot * 0.56))
    for i, (_, row) in enumerate(view.iterrows()):
        x = x_of(i)
        o, h, l, c = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        color = GREEN if c >= o else RED
        draw.line([x, y_of(h), x, y_of(l)], fill=color, width=2)
        y1, y2 = y_of(max(o, c)), y_of(min(o, c))
        if y2 - y1 < 2:
            y2 = y1 + 2
        draw.rectangle([x - body_w / 2, y1, x + body_w / 2, y2], fill=color)

    # EMA 50 et EMA 200 (comme sur un graphique préparé)
    for arr, color, width in ((ema_f, GOLD, 3), (ema_s, BLUE, 2)):
        pts = [(x_of(i), y_of(float(arr[i]))) for i in range(n) if not np.isnan(arr[i])]
        if len(pts) > 1:
            draw.line(pts, fill=color, width=width, joint="curve")

    # Légende
    lx = left + 2
    ly = bottom + 36
    draw.line([lx, ly + 8, lx + 26, ly + 8], fill=GOLD, width=3)
    draw.text((lx + 34, ly - 1), "EMA 50", fill=MUTED, font=font(16))
    draw.line([lx + 128, ly + 8, lx + 154, ly + 8], fill=BLUE, width=3)
    draw.text((lx + 162, ly - 1), "EMA 200", fill=MUTED, font=font(16))
    draw.text((W - 250, H - 40), "Capture de démonstration", fill=(82, 95, 110), font=font(15))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, format="PNG")
    return {
        "path": str(out_path), "signal": signal_side, "time": target.isoformat(),
        "bars": n, "price_min": round(p_min, 5), "price_max": round(p_max, 5),
        "close": round(float(view["close"].iloc[-1]), 5),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bars", type=int, default=110)
    parser.add_argument("--out", default=str(ROOT / "sillage" / "static" / "img" / "demo-chart.png"))
    args = parser.parse_args()
    meta = make_demo_chart(Path(args.out), args.bars)
    print(meta)


if __name__ == "__main__":
    main()
