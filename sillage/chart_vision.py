"""Lecture d'une capture de graphique : OCR de l'axe + extraction des bougies.

Fonctionne sans service externe. Tesseract est optionnel : sans lui, l'échelle
de prix est estimée à partir du prix courant (live ou saisi) et d'une amplitude
par défaut ; l'analyse technique reste calculée sur la série extraite.
"""
from __future__ import annotations

import colorsys
import hashlib
import math
import re
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from functools import lru_cache
from typing import Any

import numpy as np
import pandas as pd
from PIL import Image, ImageOps

from .strategy import DEFAULT_CONFIG, StrategyConfig, ema, signal_from_values, wilder_atr, wilder_rsi

try:  # Tesseract est optionnel
    import pytesseract  # type: ignore
except Exception:  # pragma: no cover
    pytesseract = None  # type: ignore

NUM_RE = re.compile(r"^(\d{1,2})[.,](\d{2,5})$")
PAIR_RE = re.compile(r"\b(EUR|XAU|XAG|GBP|USD|JPY|AUD|CAD|CHF)\s*[/\-]?\s*(EUR|XAU|XAG|GBP|USD|JPY|AUD|CAD|CHF)\b", re.I)
TF_RE = re.compile(r"\b(1\s*H|H1|4\s*H|H4|1\s*D|D1|15\s*M|M15|5\s*M|M5|30\s*M|M30|1\s*M|M1)\b", re.I)


class VisionError(ValueError):
    pass


_EXTRACT_CACHE: "OrderedDict[str, dict[str, Any]]" = OrderedDict()


@lru_cache(maxsize=1)
def _tesseract_available() -> bool:
    if pytesseract is None:
        return False
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


def _rgb_to_hue_sat_val(arr: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Conversion vectorisée RGB [0,255] -> HSV (hue en degrés 0..360)."""
    rgb = arr.astype(np.float32) / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    maxc = np.max(rgb, axis=-1)
    minc = np.min(rgb, axis=-1)
    delta = maxc - minc
    sat = np.where(maxc > 0, delta / np.maximum(maxc, 1e-6), 0.0)
    hue = np.zeros_like(maxc)
    mask = delta > 1e-6
    rm = mask & (maxc == r)
    gm = mask & (maxc == g) & ~rm
    bm = mask & ~rm & ~gm
    hue[rm] = ((g[rm] - b[rm]) / delta[rm]) % 6
    hue[gm] = ((b[gm] - r[gm]) / delta[gm]) + 2
    hue[bm] = ((r[bm] - g[bm]) / delta[bm]) + 4
    hue = (hue * 60.0) % 360.0
    return hue, sat, maxc


def _ocr_crop(
    gray: Image.Image, box: tuple[int, int, int, int], *, psm: int = 6,
    whitelist: str | None = None, scale: float = 1.0, timeout: float = 12.0,
) -> list[dict[str, Any]]:
    """OCR d'une zone précise (en-tête ou axe) avec délai maximal.

    Tesseract peut être lent sur de grandes images ; on ne lui envoie que des
    bandes étroites et on coupe court au-delà de `timeout` secondes.
    """
    x0, y0, x1, y1 = box
    x0, y0 = max(0, int(x0)), max(0, int(y0))
    x1, y1 = min(gray.width, int(x1)), min(gray.height, int(y1))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return []
    crop = gray.crop((x0, y0, x1, y1))
    if scale != 1.0:
        crop = crop.resize((max(1, int(crop.width * scale)), max(1, int(crop.height * scale))),
                           Image.Resampling.LANCZOS)
    config = f"--psm {psm}"
    if whitelist:
        config += f" -c tessedit_char_whitelist={whitelist}"
    try:
        data = pytesseract.image_to_data(crop, config=config, timeout=timeout,
                                         output_type=pytesseract.Output.DICT)
    except Exception:
        return []
    tokens: list[dict[str, Any]] = []
    for i, raw in enumerate(data.get("text", [])):
        text = (raw or "").strip()
        if not text:
            continue
        try:
            conf = float(data["conf"][i])
        except Exception:
            conf = 0.0
        if conf < 25:
            continue
        x = x0 + float(data["left"][i]) / scale
        y = y0 + float(data["top"][i]) / scale
        w = float(data["width"][i]) / scale
        h = float(data["height"][i]) / scale
        tokens.append({"text": text, "x": x, "y": y, "w": w, "h": h,
                       "cx": x + w / 2, "cy": y + h / 2, "conf": conf})
    return tokens


def _ocr_tokens(img: Image.Image) -> tuple[list[dict[str, Any]], str]:
    if not _tesseract_available():
        return [], ""
    gray = ImageOps.grayscale(img)
    w, h = gray.size
    scale = 1.5 if w < 1400 else 1.0

    def header_job() -> list[dict[str, Any]]:
        # Bande de titre : symbole + unité de temps (haut gauche, pleine largeur).
        return _ocr_crop(gray, (0, 0, w, int(h * 0.085)), psm=6, scale=scale, timeout=15.0)

    def axis_job() -> list[dict[str, Any]]:
        tokens = _ocr_crop(
            gray, (int(w * 0.845), int(h * 0.04), w, int(h * 0.97)),
            psm=6, whitelist="0123456789.,", scale=scale, timeout=12.0,
        )
        numeric = [t for t in tokens if NUM_RE.match(t["text"])]
        if len(numeric) < 2:
            left = _ocr_crop(
                gray, (0, int(h * 0.04), int(w * 0.155), int(h * 0.97)),
                psm=6, whitelist="0123456789.,", scale=scale, timeout=12.0,
            )
            tokens = tokens + left
        return tokens

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_header = pool.submit(header_job)
        f_axis = pool.submit(axis_job)
        header_tokens = f_header.result()
        axis_tokens = f_axis.result()

    tokens = header_tokens + axis_tokens
    text = " ".join(t["text"] for t in tokens)
    return tokens, text


def _fit_price_scale(tokens: list[dict[str, Any]], width: int, height: int) -> dict[str, Any] | None:
    """Trouve l'axe des prix (droite ou gauche) et ajuste prix = a*y + b."""
    candidates: dict[str, list[tuple[float, float, float]]] = {"right": [], "left": []}
    for t in tokens:
        m = NUM_RE.match(t["text"])
        if not m:
            continue
        value = float(f"{m.group(1)}.{m.group(2)}")
        if not (0.2 <= value <= 5000.0):
            continue
        # Les étiquettes d'axe sont sur les bords, pas dans la zone de dessin
        if t["cx"] >= width * 0.72:
            candidates["right"].append((t["cy"], value, t["conf"]))
        elif t["cx"] <= width * 0.20:
            candidates["left"].append((t["cy"], value, t["conf"]))

    best: dict[str, Any] | None = None
    for side, pts in candidates.items():
        # Dédupliquer les étiquettes proches en y
        pts = sorted(pts, key=lambda p: p[0])
        dedup: list[tuple[float, float, float]] = []
        for p in pts:
            if dedup and abs(p[0] - dedup[-1][0]) < 6:
                if p[2] > dedup[-1][2]:
                    dedup[-1] = p
            else:
                dedup.append(p)
        if len(dedup) < 2:
            continue
        ys = np.array([p[0] for p in dedup], dtype=float)
        vals = np.array([p[1] for p in dedup], dtype=float)
        # Itérer un ajustement robuste simple
        for _ in range(3):
            if len(ys) < 2:
                break
            a, b = np.polyfit(ys, vals, 1)
            pred = a * ys + b
            resid = np.abs(vals - pred)
            tol = max(float(np.median(resid)) * 2.5, 1e-5, abs(a) * 8)
            keep = resid <= tol
            if keep.all() or keep.sum() < 2:
                break
            ys, vals = ys[keep], vals[keep]
        if len(ys) < 2:
            continue
        a, b = np.polyfit(ys, vals, 1)
        if a >= -1e-7:  # les prix doivent décroître quand y augmente
            continue
        pred = a * ys + b
        rmse = float(np.sqrt(np.mean((pred - vals) ** 2)))
        span = float(vals.max() - vals.min())
        if span <= 0:
            continue
        quality = len(ys) / (1.0 + rmse / max(span, 1e-9) * 20.0)
        if best is None or quality > best["quality"]:
            best = {
                "a": float(a), "b": float(b), "side": side, "labels": int(len(ys)),
                "rmse": round(rmse, 6), "quality": float(quality),
                "y_min": float(ys.min()), "y_max": float(ys.max()),
                "values": [round(float(v), 5) for v in vals],
            }
    return best


def _dominant_candle_colors(hue: np.ndarray, sat: np.ndarray, val: np.ndarray, mask_region: np.ndarray) -> list[dict[str, Any]]:
    """Détecte les deux teintes dominantes des bougies (hausse / baisse).

    Histogramme fin (5°) sans lissage large, pour ne pas fusionner la couleur
    des bougies avec celle d'une moyenne mobile (or/bleu) traversant le graphe.
    """
    m = mask_region & (sat > 0.28) & (val > 0.30)
    if m.sum() < 200:
        return []
    hs = hue[m]
    bins = np.floor(hs / 5.0).astype(int) % 72
    counts = np.bincount(bins, minlength=72)
    order = np.argsort(counts)[::-1]
    picked: list[dict[str, Any]] = []
    for idx in order:
        if counts[idx] < 80:
            break
        center = (int(idx) * 5.0 + 2.5) % 360.0
        if any(min(abs(center - p["hue"]), 360 - abs(center - p["hue"])) < 45 for p in picked):
            continue
        members = np.abs(((hs - center + 180) % 360) - 180) < 14
        if members.sum() < 60:
            continue
        sat_mean = float(sat[m][members].mean())
        val_mean = float(val[m][members].mean())
        rgb_mean = np.array(colorsys.hsv_to_rgb(center / 360.0, sat_mean, val_mean)) * 255.0
        is_bull = 80 <= center <= 210  # vert / turquoise / cyan
        picked.append({
            "hue": float(center), "count": int(members.sum()),
            "rgb": [int(x) for x in rgb_mean], "is_bull": bool(is_bull),
        })
        if len(picked) == 2:
            break
    if len(picked) == 2 and picked[0]["is_bull"] == picked[1]["is_bull"]:
        picked.sort(key=lambda p: p["hue"])
    else:
        picked.sort(key=lambda p: 0 if p["is_bull"] else 1)
    return picked


def _extract_bars(
    img: Image.Image,
    tokens: list[dict[str, Any]],
    scale: dict[str, Any] | None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    arr = np.asarray(img.convert("RGB"), dtype=np.uint8)
    h, w, _ = arr.shape
    hue, sat, val = _rgb_to_hue_sat_val(arr)

    # Zone de recherche initiale : on évite l'en-tête (haut) et le pied de page
    if scale is not None:
        axis_side = scale["side"]
        if axis_side == "right":
            axis_tokens = [t for t in tokens if NUM_RE.match(t["text"]) and t["cx"] >= w * 0.72]
            x_plot_min = 0
            x_plot_max = int(min([t["x"] for t in axis_tokens] or [w * 0.88]) - 8)
        else:
            axis_tokens = [t for t in tokens if NUM_RE.match(t["text"]) and t["cx"] <= w * 0.20]
            x_plot_min = int(max([t["x"] + t["w"] for t in axis_tokens] or [w * 0.12]) + 8)
            x_plot_max = w
        y_plot_min = int(max(0, scale["y_min"] - 36))
        y_plot_max = int(min(h, scale["y_max"] + 36))
    else:
        x_plot_min, x_plot_max = int(w * 0.02), int(w * 0.94)
        y_plot_min, y_plot_max = int(h * 0.07), int(h * 0.90)

    region = np.zeros_like(sat, dtype=bool)
    region[y_plot_min:y_plot_max, x_plot_min:x_plot_max] = True

    colors = _dominant_candle_colors(hue, sat, val, region)
    if not colors:
        # Repli : zones très contrastées (graphique clair ou bougies blanches)
        gray = arr.mean(axis=2)
        bg_val = float(np.median(gray[region]))
        contrast = np.abs(gray - bg_val)
        candle_mask = region & (((sat > 0.15) & (contrast > 30)) | (contrast > 75))
        color_map = None
    else:
        candle_mask = np.zeros_like(sat, dtype=bool)
        for c in colors:
            dist = np.abs(((hue - c["hue"] + 180) % 360) - 180)
            candle_mask |= region & (dist < 17) & (sat > 0.28) & (val > 0.28)
        color_map = colors

    # Limiter aux zones où il y a assez de pixels de bougies
    if candle_mask.sum() < 80:
        raise VisionError("Impossible de détecter les bougies sur cette capture. Utilise une capture nette de graphique en chandeliers.")

    # Bornes horizontales réelles des bougies
    col_counts = candle_mask.sum(axis=0)
    occupied_cols = np.where(col_counts >= 1)[0]
    if len(occupied_cols) < 10:
        raise VisionError("Trop peu de bougies détectées. Cadre le graphique en chandeliers, sans panneau latéral.")
    x_first, x_last = int(occupied_cols.min()), int(occupied_cols.max())

    # Si l'axe OCR n'est pas détecté, resserrer la zone verticale sur les lignes denses en bougies
    if scale is None:
        row_counts = candle_mask.sum(axis=1)
        active_rows = np.where(row_counts >= 1)[0]
        if len(active_rows):
            # Plus longue plage continue (tolérance 12 px)
            runs: list[tuple[int, int]] = []
            start = prev = int(active_rows[0])
            for r in active_rows[1:]:
                r = int(r)
                if r - prev > 12:
                    runs.append((start, prev))
                    start = r
                prev = r
            runs.append((start, prev))
            y_plot_min, y_plot_max = max(runs, key=lambda ab: ab[1] - ab[0])
            # Éviter de prendre une barre de volume collée en bas : on garde 82 % supérieurs si très haute
            if y_plot_max - y_plot_min > 0.85 * h:
                y_plot_max = y_plot_min + int((y_plot_max - y_plot_min) * 0.82)

    # Regrouper les colonnes occupées en bougies (runs contigus)
    runs_x: list[tuple[int, int]] = []
    in_run = False
    run_start = 0
    for x in range(w):
        occ = col_counts[x] >= 1 and x_plot_min <= x <= x_plot_max
        if occ and not in_run:
            in_run, run_start = True, x
        elif not occ and in_run:
            in_run = False
            if x - run_start >= 1:
                runs_x.append((run_start, x - 1))
    if in_run:
        runs_x.append((run_start, w - 1))

    # Nettoyer : retirer les clusters trop à l'écart (icônes, badges)
    if len(runs_x) > 8:
        centers = np.array([(a + b) / 2 for a, b in runs_x])
        gaps = np.diff(centers)
        med_gap = float(np.median(gaps))
        runs_x = [r for r, g in zip(runs_x, list(gaps) + [med_gap]) if g <= max(med_gap * 3.5, 40)]
        # Retirer les clusters minuscules isolés en bord de graphique
        if len(runs_x) > 8:
            widths = np.array([b - a + 1 for a, b in runs_x])
            med_w = float(np.median(widths))
            runs_x = [r for r, wd in zip(runs_x, widths) if wd <= max(med_w * 3.0, 30)]

    # Fusionner les fragments d'une même bougie (wick séparé du corps par une colonne vide)
    if len(runs_x) > 8:
        centers = [(a + b) / 2 for a, b in runs_x]
        gaps = np.diff(centers)
        med_gap = float(np.median(gaps))
        merged: list[tuple[int, int]] = [runs_x[0]]
        for r, g in zip(runs_x[1:], gaps):
            if g < max(3.0, med_gap * 0.42):
                merged[-1] = (merged[-1][0], r[1])
            else:
                merged.append(r)
        runs_x = merged

    if len(runs_x) > 350:
        # Trop de clusters : probablement du bruit ; garder les plus larges régulièrement espacés
        runs_x = runs_x[:350]

    if len(runs_x) < 12:
        # Repli : découpage en colonnes régulières sur la zone des bougies
        n_bins = 90
        edges = np.linspace(x_first, x_last + 1, n_bins + 1).astype(int)
        runs_x = [(int(edges[i]), max(int(edges[i]), int(edges[i + 1]) - 1)) for i in range(n_bins)]

    bars: list[dict[str, Any]] = []
    for (x0, x1) in runs_x:
        sub = candle_mask[:, x0:x1 + 1]
        if sub.sum() < 3:
            continue
        ys, xs = np.where(sub)
        if len(ys) < 3:
            continue
        y_min, y_max = int(ys.min()), int(ys.max())
        row_counts = sub.sum(axis=1)
        max_w = int(row_counts.max())
        if max_w <= 0:
            continue
        body_rows = np.where(row_counts >= max(2, int(math.ceil(max_w * 0.45))))[0]
        if len(body_rows) == 0:
            body_rows = np.array([y_min, y_max])
        body_top, body_bottom = int(body_rows.min()), int(body_rows.max())

        # Couleur / direction de la bougie
        body_slice = sub[body_top:body_bottom + 1, :]
        by, bx = np.where(body_slice)
        if color_map is not None and len(by):
            # Compter les pixels proches de chaque teinte dominante
            pix_h = hue[body_top + by, x0 + bx]
            counts = [int((np.abs(((pix_h - c["hue"] + 180) % 360) - 180) < 30).sum()) for c in color_map]
            winner = int(np.argmax(counts))
            bullish = bool(color_map[winner].get("is_bull", True))
        else:
            bullish = True
        if len(color_map or []) == 2 and color_map[0].get("is_bull") == color_map[1].get("is_bull"):
            # Repli thème monochrome : utiliser la clôture précédente plus tard
            bullish = True

        close_y = body_top if bullish else body_bottom
        open_y = body_bottom if bullish else body_top
        bars.append({
            "x": int((x0 + x1) // 2), "x0": int(x0), "x1": int(x1),
            "y_high": y_min, "y_low": y_max,
            "y_open": open_y, "y_close": close_y,
            "bullish": bullish,
        })

    if len(bars) < 8:
        raise VisionError("Trop peu de bougies exploitables. Essaie une capture plus large et plus nette.")

    bars.sort(key=lambda b: b["x"])
    # Retirer les doublons trop proches
    cleaned: list[dict[str, Any]] = []
    for b in bars:
        if cleaned and b["x"] - cleaned[-1]["x"] < 2:
            continue
        cleaned.append(b)

    meta = {
        "plot_box": {
            "x_min": x_first, "x_max": x_last,
            "y_min": int(min(b["y_high"] for b in cleaned)),
            "y_max": int(max(b["y_low"] for b in cleaned)),
            "width": w, "height": h,
        },
        "candle_colors": colors,
        "bars_count": len(cleaned),
    }
    return pd.DataFrame(cleaned), meta


def _extract_pair_timeframe(text: str) -> tuple[str, str]:
    pair = "EUR/USD"
    m = PAIR_RE.search(text)
    if m:
        a, b = m.group(1).upper(), m.group(2).upper()
        if a == b:
            pair = "EUR/USD"
        else:
            pair = f"{a}/{b}"
    tf = "H1"
    # Retire le symbole avant de chercher l'unité de temps : « XAUUSD 15m »
    # ou « EURUSDH1 » ne doivent pas confondre D1/M15 avec le nom de la paire.
    rest = text
    if m:
        rest = text[:m.start()] + " " + text[m.end():]
    tm = TF_RE.search(rest.upper())
    if tm:
        raw = tm.group(1).upper().replace(" ", "")
        mapping = {"1H": "H1", "H1": "H1", "4H": "H4", "H4": "H4", "1D": "D1", "D1": "D1",
                   "15M": "M15", "M15": "M15", "5M": "M5", "M5": "M5", "30M": "M30",
                   "M30": "M30", "1M": "M1", "M1": "M1"}
        tf = mapping.get(raw, "H1")
    return pair, tf


def _bar_to_prices(bars: pd.DataFrame, scale: dict[str, Any] | None, *,
                   manual_current_price: float | None, manual_amplitude_pips: float | None,
                   live_price: float | None, cfg: StrategyConfig) -> tuple[pd.DataFrame, dict[str, Any]]:
    df = bars.copy().reset_index(drop=True)
    out = pd.DataFrame(index=pd.RangeIndex(len(df)))

    if scale is not None:
        a, b = scale["a"], scale["b"]
        out["open"] = a * df["y_open"] + b
        out["close"] = a * df["y_close"] + b
        out["high"] = a * df["y_high"] + b
        out["low"] = a * df["y_low"] + b
        # Corriger high/low si l'arrondi d'extraction les inverse
        out["high"] = out[["open", "close", "high"]].max(axis=1)
        out["low"] = out[["open", "close", "low"]].min(axis=1)
        scale_info = {"source": "ocr", "a": a, "b": b, "labels": scale["labels"], "rmse": scale["rmse"]}
        # Ancrage manuel éventuel du dernier prix
        if manual_current_price is not None:
            offset = float(manual_current_price) - float(out["close"].iloc[-1])
            for col in ("open", "close", "high", "low"):
                out[col] += offset
            scale_info["source"] = "ocr+manuel"
            scale_info["manual_offset"] = round(offset, 5)
            scale_info["a"] = a
            scale_info["b"] = b + offset
    else:
        # Échelle estimée : le dernier close vaut le prix de référence, et la hauteur
        # de la zone correspond à une amplitude en pips.
        anchor = manual_current_price if manual_current_price is not None else (live_price if live_price is not None else 1.07)
        amplitude_pips = float(manual_amplitude_pips or 160.0)
        y_max = float(df["y_low"].max())
        y_min = float(df["y_high"].min())
        # pente : 1 pixel = amplitude / hauteur de zone
        span_px = max(y_max - y_min, 1.0)
        slope = -(amplitude_pips * cfg.pip_size) / span_px  # prix par pixel
        # Le dernier close doit valoir anchor
        last_yc = float(df["y_close"].iloc[-1])
        intercept = anchor - slope * last_yc
        out["open"] = slope * df["y_open"] + intercept
        out["close"] = slope * df["y_close"] + intercept
        out["high"] = slope * df["y_high"] + intercept
        out["low"] = slope * df["y_low"] + intercept
        out["high"] = out[["open", "close", "high"]].max(axis=1)
        out["low"] = out[["open", "close", "low"]].min(axis=1)
        scale_info = {"source": "estimation", "a": slope, "b": intercept,
                      "amplitude_pips": amplitude_pips, "anchor": anchor}
    # Assurer une cohérence haute/basse
    out["high"] = out[["open", "high", "close"]].max(axis=1)
    out["low"] = out[["open", "low", "close"]].min(axis=1)
    out = out[["open", "high", "low", "close"]].astype(float)
    return out, scale_info


def _swing_levels(highs: pd.Series, lows: pd.Series, close: float) -> dict[str, Any]:
    n = len(highs)
    win = 3
    swing_highs: list[float] = []
    swing_lows: list[float] = []
    for i in range(win, n - win):
        if highs.iloc[i] >= highs.iloc[i - win:i + win + 1].max():
            swing_highs.append(float(highs.iloc[i]))
        if lows.iloc[i] <= lows.iloc[i - win:i + win + 1].min():
            swing_lows.append(float(lows.iloc[i]))
    supports = sorted([v for v in swing_lows if v < close], reverse=True)
    resistances = sorted([v for v in swing_highs if v > close])
    return {
        "support": round(supports[0], 5) if supports else None,
        "resistance": round(resistances[0], 5) if resistances else None,
        "swing_high": round(max(swing_highs), 5) if swing_highs else round(float(highs.max()), 5),
        "swing_low": round(min(swing_lows), 5) if swing_lows else round(float(lows.min()), 5),
        "swing_highs_last": [round(v, 5) for v in swing_highs[-3:]],
        "swing_lows_last": [round(v, 5) for v in swing_lows[-3:]],
    }


def analyze_chart(
    image: Image.Image,
    *,
    cfg: StrategyConfig = DEFAULT_CONFIG,
    manual_current_price: float | None = None,
    manual_amplitude_pips: float | None = None,
    live_price: float | None = None,
) -> dict[str, Any]:
    """Analyse complète d'une capture : OCR, bougies, indicateurs, biais."""
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    if image.width > 2200:
        ratio = 2200 / image.width
        image = image.resize((2200, int(image.height * ratio)), Image.Resampling.LANCZOS)
    if image.width < 400 or image.height < 300:
        raise VisionError("Image trop petite : utilise une capture d'au moins 400×300 px.")

    digest = hashlib.sha256(image.tobytes()).hexdigest()
    cached = _EXTRACT_CACHE.get(digest)
    if cached is None:
        tokens, ocr_text = _ocr_tokens(image)
        pair, timeframe = _extract_pair_timeframe(ocr_text)
        scale = _fit_price_scale(tokens, image.width, image.height)
        bars, meta = _extract_bars(image, tokens, scale)
        cached = {"tokens": tokens, "ocr_text": ocr_text, "pair": pair,
                  "timeframe": timeframe, "scale": scale, "bars": bars, "meta": meta}
        # N'empoisonne pas le cache si l'OCR était disponible mais a expiré :
        # l'analyse suivante pourra retenter la lecture de l'axe des prix.
        if scale is not None or not _tesseract_available():
            _EXTRACT_CACHE[digest] = cached
            while len(_EXTRACT_CACHE) > 6:
                _EXTRACT_CACHE.popitem(last=False)
    else:
        _EXTRACT_CACHE.move_to_end(digest)
    pair, timeframe = cached["pair"], cached["timeframe"]
    scale = cached["scale"]
    bars, meta = cached["bars"], cached["meta"]
    prices, scale_info = _bar_to_prices(
        bars, scale, manual_current_price=manual_current_price,
        manual_amplitude_pips=manual_amplitude_pips, live_price=live_price, cfg=cfg,
    )

    # Indicateurs sur la série extraite
    n = len(prices)
    closes = prices["close"]
    highs = prices["high"]
    lows = prices["low"]
    use_cfg = replace(cfg, use_d1_filter=False)
    ema_fast = ema(closes, min(cfg.ema_fast, max(10, n // 2 + 1)))
    ema_slow = ema(closes, min(cfg.ema_slow, max(20, n - 2)))
    rsi = wilder_rsi(closes, cfg.rsi_period)
    atr = wilder_atr(prices, cfg.atr_period)

    rsi_now = float(rsi.iloc[-1]) if pd.notna(rsi.iloc[-1]) else 50.0
    rsi_prev = float(rsi.iloc[-2]) if n >= 2 and pd.notna(rsi.iloc[-2]) else 50.0
    atr_val = float(atr.iloc[-1]) if pd.notna(atr.iloc[-1]) else float((highs - lows).tail(14).mean())
    close_now = float(closes.iloc[-1])
    ef_now = float(ema_fast.iloc[-1])
    es_now = float(ema_slow.iloc[-1])

    prev_rsi_series = rsi.shift(1)
    look = cfg.rsi_lookback
    rsi_min = float(prev_rsi_series.tail(look).min()) if n > look else float(prev_rsi_series.min())
    rsi_max = float(prev_rsi_series.tail(look).max()) if n > look else float(prev_rsi_series.max())

    visual_signal = signal_from_values(
        close=close_now, ema_fast=ef_now, ema_slow=es_now,
        d1_close=None, d1_ema=None, rsi_prev=rsi_prev, rsi_now=rsi_now,
        rsi_lookback_min=rsi_min, rsi_lookback_max=rsi_max, cfg=use_cfg,
    )

    # Structure et tendance
    trend_up = bool(ef_now > es_now and close_now > es_now)
    trend_down = bool(ef_now < es_now and close_now < es_now)
    if trend_up:
        trend = "bullish"
    elif trend_down:
        trend = "bearish"
    else:
        trend = "range"

    levels = _swing_levels(highs, lows, close_now)
    sh = levels.get("swing_highs_last") or []
    sl = levels.get("swing_lows_last") or []
    structure_bull = len(sh) >= 2 and len(sl) >= 2 and sh[-1] > sh[-2] and sl[-1] > sl[-2]
    structure_bear = len(sh) >= 2 and len(sl) >= 2 and sh[-1] < sh[-2] and sl[-1] < sl[-2]

    # Score de setup (0-100), même logique que les règles, avec dégradation douce
    pullback_bull = rsi_min <= cfg.rsi_pullback_low or (rsi.tail(min(n, look + 4)).min() <= cfg.rsi_pullback_low)
    pullback_bear = rsi_max >= cfg.rsi_pullback_high or (rsi.tail(min(n, look + 4)).max() >= cfg.rsi_pullback_high)
    cross_bull = rsi_prev <= cfg.rsi_mid < rsi_now
    cross_bear = rsi_prev >= cfg.rsi_mid > rsi_now
    recovering_bull = rsi_now > rsi_prev and rsi_now >= 45
    recovering_bear = rsi_now < rsi_prev and rsi_now <= 55

    if visual_signal > 0:
        side, status = "BUY", "valid"
        score = 72.0 + (8 if structure_bull else 0) + (6 if closes.iloc[-1] > closes.iloc[-2] else 0)
    elif visual_signal < 0:
        side, status = "SELL", "valid"
        score = 72.0 + (8 if structure_bear else 0) + (6 if closes.iloc[-1] < closes.iloc[-2] else 0)
    elif trend == "bullish":
        score = 30.0
        score += 20 if pullback_bull else 0
        score += 22 if cross_bull else (10 if recovering_bull and pullback_bull else 0)
        score += 10 if structure_bull else 0
        score += 5 if closes.iloc[-1] >= closes.iloc[-2] else 0
        side = "BUY" if score >= 55 else "WAIT"
        status = "forming" if side != "WAIT" else "wait"
    elif trend == "bearish":
        score = 30.0
        score += 20 if pullback_bear else 0
        score += 22 if cross_bear else (10 if recovering_bear and pullback_bear else 0)
        score += 10 if structure_bear else 0
        score += 5 if closes.iloc[-1] <= closes.iloc[-2] else 0
        side = "SELL" if score >= 55 else "WAIT"
        status = "forming" if side != "WAIT" else "wait"
    else:
        score, side, status = 24.0, "WAIT", "wait"

    if scale_info["source"] == "estimation":
        score = max(0.0, score - 8.0)
    if pair != "EUR/USD":
        score = max(0.0, score - 15.0)
    score = round(min(96.0, max(5.0, score)), 1)

    # Conversion des niveaux en pourcentage de l'image pour l'overlay
    def price_to_y_pct(price: float) -> float | None:
        a, b = scale_info.get("a"), scale_info.get("b")
        if a is None or b is None or abs(a) < 1e-12:
            return None
        y = (price - b) / a
        return round(float(y) / image.height * 100.0, 2)

    # Niveaux indicatifs de trade (SL/TP réels calculés par build_plan_from_setup)
    atr_pips = atr_val / cfg.pip_size
    sl_pips = max(cfg.min_sl_pips, min(cfg.max_sl_pips, cfg.sl_atr_mult * atr_pips))
    direction = 1 if side == "BUY" else (-1 if side == "SELL" else 0)
    preview_entry = close_now
    preview_sl = preview_entry - direction * sl_pips * cfg.pip_size if direction else None
    preview_tp = preview_entry + direction * sl_pips * cfg.tp_r_multiple * cfg.pip_size if direction else None

    # Mini-série pour l'interface (downsample doux à 120 points max)
    series_idx = np.linspace(0, n - 1, min(n, 120)).astype(int)
    chart_series = {
        "close": [round(float(closes.iloc[i]), 5) for i in series_idx],
        "high": [round(float(highs.iloc[i]), 5) for i in series_idx],
        "low": [round(float(lows.iloc[i]), 5) for i in series_idx],
        "ema_fast": [round(float(ema_fast.iloc[i]), 5) for i in series_idx],
        "ema_slow": [round(float(ema_slow.iloc[i]), 5) for i in series_idx],
        "rsi": [round(float(v), 2) if pd.notna(v) else None for v in rsi.iloc[series_idx]],
    }

    warnings: list[str] = []
    if scale_info["source"] == "estimation":
        warnings.append("Axe des prix non lu par OCR : échelle estimée. Installe Tesseract ou saisis le prix courant et l'amplitude pour plus de précision.")
    if pair != "EUR/USD":
        warnings.append(f"Paire détectée : {pair}. La stratégie SILLAGE est calibrée pour EUR/USD.")
    if timeframe != "H1":
        warnings.append(f"Unité de temps détectée : {timeframe}. La stratégie est prévue pour H1.")
    if not _tesseract_available():
        warnings.append("Tesseract n'est pas installé : lecture des textes limitée (l'analyse des bougies reste active).")

    features = {
        "pair": pair,
        "timeframe": timeframe,
        "trend": trend,
        "structure": "higher_highs_higher_lows" if structure_bull else ("lower_highs_lower_lows" if structure_bear else "mixed"),
        "close": round(close_now, 5),
        "ema_fast": round(ef_now, 5),
        "ema_slow": round(es_now, 5),
        "rsi": round(rsi_now, 2),
        "rsi_prev": round(rsi_prev, 2),
        "rsi_lookback_min": round(rsi_min, 2),
        "rsi_lookback_max": round(rsi_max, 2),
        "atr": round(atr_val, 5),
        "atr_pips": round(atr_pips, 2),
        "pullback_bull": bool(pullback_bull),
        "pullback_bear": bool(pullback_bear),
        "cross_bull": bool(cross_bull),
        "cross_bear": bool(cross_bear),
        "visual_signal": int(visual_signal),
        "support": levels["support"],
        "resistance": levels["resistance"],
        "swing_high": levels["swing_high"],
        "swing_low": levels["swing_low"],
        "bars": int(n),
    }
    return {
        "pair": pair,
        "timeframe": timeframe,
        "image": {"width": image.width, "height": image.height},
        "scale": scale_info,
        "ocr_available": _tesseract_available(),
        "ocr_pair_timeframe": {"pair": pair, "timeframe": timeframe},
        "bars_detected": int(meta["bars_count"]),
        "plot_box": meta["plot_box"],
        "candle_colors": meta.get("candle_colors", []),
        "features": features,
        "direction": side,
        "status": status,
        "confidence_vision": score,
        "preview_levels": {
            "entry": round(preview_entry, 5),
            "sl": round(preview_sl, 5) if preview_sl is not None else None,
            "tp": round(preview_tp, 5) if preview_tp is not None else None,
            "sl_pips": round(sl_pips, 2),
            "atr_pips": round(atr_pips, 2),
        },
        "overlay": {
            "entry": price_to_y_pct(preview_entry),
            "sl": price_to_y_pct(preview_sl) if preview_sl is not None else None,
            "tp": price_to_y_pct(preview_tp) if preview_tp is not None else None,
            "plot_top_pct": round(meta["plot_box"]["y_min"] / image.height * 100.0, 2),
            "plot_bottom_pct": round(meta["plot_box"]["y_max"] / image.height * 100.0, 2),
        },
        "chart_series": chart_series,
        "warnings": warnings,
    }
