"""Orchestration de l'analyse d'une capture : vision + stratégie + risque."""
from __future__ import annotations

import io
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from . import storage
from .chart_vision import VisionError, analyze_chart
from .market_data import MarketDataService
from .strategy import (
    DEFAULT_CONFIG, StrategyConfig, build_plan_from_setup, check_risk,
    position_size, session_status,
)

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_FORMATS = {"PNG", "JPEG", "WEBP"}


def _load_image(data: bytes) -> Image.Image:
    if len(data) == 0:
        raise VisionError("Fichier vide.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise VisionError("Image trop lourde (8 Mo maximum).")
    try:
        image = Image.open(io.BytesIO(data))
        image.verify()
        image = Image.open(io.BytesIO(data))
        if image.format not in ALLOWED_FORMATS:
            raise VisionError("Format non supporté : utilise PNG, JPEG ou WebP.")
        image.load()
        if image.width * image.height > 16_000_000:
            raise VisionError("Image trop grande (16 mégapixels maximum).")
        return image.convert("RGB")
    except VisionError:
        raise
    except Exception as exc:
        raise VisionError(
            "Image illisible ou corrompue : utilise une capture PNG, JPEG ou WebP."
        ) from exc


def _strategy_checklist(vision: dict[str, Any], side: str, market: dict[str, Any] | None) -> list[dict[str, str]]:
    f = vision["features"]
    checks: list[dict[str, str]] = []
    want_bull = side == "BUY"
    want_bear = side == "SELL"

    def add(key: str, label: str, status: str, detail: str) -> None:
        checks.append({"key": key, "label": label, "status": status, "detail": detail})

    # Tendance
    trend_ok = (want_bull and f["trend"] == "bullish") or (want_bear and f["trend"] == "bearish")
    add("trend", "Tendance H1 (EMA 50/200)", "pass" if trend_ok else "fail",
        f"EMA rapide {f['ema_fast']:.5f} {'>' if f['ema_fast'] > f['ema_slow'] else '<'} EMA lente {f['ema_slow']:.5f} · tendance {f['trend']}.")

    # Filtre D1 (contexte marché)
    if market and market.get("d1_bias") in ("bullish", "bearish"):
        d1_ok = (want_bull and market["d1_bias"] == "bullish") or (want_bear and market["d1_bias"] == "bearish")
        add("d1", "Régime D1 (EMA 200)", "pass" if d1_ok else "warn",
            f"Contexte D1 {market['d1_bias']} (données {market.get('source_label', 'marché')}).")
    else:
        add("d1", "Régime D1 (EMA 200)", "warn", "Contexte D1 indisponible sur une capture seule.")

    # Repli
    pull_ok = f["pullback_bull"] if want_bull else f["pullback_bear"]
    add("pullback", "Repli RSI (≤40 / ≥60)", "pass" if pull_ok else "warn",
        f"RSI min/max des 5 dernières barres : {f['rsi_lookback_min']:.1f} / {f['rsi_lookback_max']:.1f}.")

    # Retournement
    cross_ok = (f["cross_bull"] if want_bull else f["cross_bear"]) and f["visual_signal"] == (1 if want_bull else -1)
    if cross_ok:
        status, detail = "pass", f"RSI {f['rsi_prev']:.1f} → {f['rsi']:.1f} : croisement du seuil 50 confirmé."
    elif (want_bull and f["rsi"] > 50 and f["rsi"] > f["rsi_prev"]) or (want_bear and f["rsi"] < 50 and f["rsi"] < f["rsi_prev"]):
        status, detail = "warn", f"RSI {f['rsi_prev']:.1f} → {f['rsi']:.1f} : impulsion favorable mais croisement exact non confirmé."
    else:
        status, detail = "fail", f"RSI {f['rsi_prev']:.1f} → {f['rsi']:.1f} : pas de retournement net."
    add("trigger", "Retournement RSI(14) > 50 / < 50", status, detail)

    # Structure
    structure_ok = (want_bull and f["structure"] == "higher_highs_higher_lows") or (want_bear and f["structure"] == "lower_highs_lower_lows")
    add("structure", "Structure de marché", "pass" if structure_ok else "warn",
        "Sommets et creux alignés dans le sens du trade." if structure_ok
        else "Structure mixte : attends une confirmation des creux/sommets.")

    # Session
    sess = vision.get("_session") or session_status()
    if sess["is_open"]:
        add("session", "Fenêtre 07h–17h UTC", "pass", sess["label"])
    else:
        add("session", "Fenêtre 07h–17h UTC", "warn", sess["label"] + " — simulation possible, réel bloqué.")

    # Qualité de lecture
    scale_source = vision.get("scale", {}).get("source", "estimation")
    add("vision", "Lecture de l'échelle", "pass" if scale_source.startswith("ocr") else "warn",
        "Axe des prix lu par OCR." if scale_source.startswith("ocr")
        else "Échelle estimée : vérifie le prix courant avant d'exécuter.")
    return checks


def _rationale(vision: dict[str, Any], side: str) -> list[str]:
    f = vision["features"]
    out: list[str] = []
    if side == "BUY":
        out.append(f"Tendance haussière : EMA rapide au-dessus de l'EMA lente, prix au-dessus ({f['close']:.5f}).")
        if f["pullback_bull"]:
            out.append(f"Repli acheté : le RSI est descendu sous 40 dans la fenêtre récente (min {f['rsi_lookback_min']:.1f}).")
        out.append(f"RSI(14) : {f['rsi_prev']:.1f} → {f['rsi']:.1f} (retour au-dessus de 50).")
        if f["support"]:
            out.append(f"Premier support visible : {f['support']:.5f}.")
    elif side == "SELL":
        out.append(f"Tendance baissière : EMA rapide sous l'EMA lente, prix sous l'EMA lente ({f['close']:.5f}).")
        if f["pullback_bear"]:
            out.append(f"Rebond vendu : le RSI est remonté au-dessus de 60 dans la fenêtre récente (max {f['rsi_lookback_max']:.1f}).")
        out.append(f"RSI(14) : {f['rsi_prev']:.1f} → {f['rsi']:.1f} (retour sous 50).")
        if f["resistance"]:
            out.append(f"Première résistance visible : {f['resistance']:.5f}.")
    else:
        out.append("Aucun alignement clair tendance + repli + retournement : rester à l'écart.")
    out.append(f"Volatilité extraite : ATR ≈ {f['atr_pips']:.1f} pips · stop 1,5×ATR borné à 8–38 pips.")
    return out


def _base_result(
    *,
    image_bytes: bytes,
    image_url: str,
    cfg: StrategyConfig,
    market_service: MarketDataService,
    manual_current_price: float | None = None,
    manual_amplitude_pips: float | None = None,
    save_chart: bool = True,
    filename_ext: str = "png",
) -> dict[str, Any]:
    image = _load_image(image_bytes)
    state = storage.load_state()
    paper_balance = float(state.get("paper", {}).get("balance", cfg.initial_balance))
    market: dict[str, Any] | None = None
    try:
        market = market_service.snapshot(cfg)
    except Exception:
        market = None
    live_price = float(market["price"]) if market and market.get("price") else None

    vision = analyze_chart(
        image, cfg=cfg, manual_current_price=manual_current_price,
        manual_amplitude_pips=manual_amplitude_pips, live_price=live_price,
    )
    sess = session_status(cfg=cfg)
    vision["_session"] = sess

    side = vision["direction"]
    status = vision["status"]
    f = vision["features"]

    # Confluence D1 et confiance ajustée
    confidence = float(vision["confidence_vision"])
    d1_match = False
    d1_conflict = False
    if market and market.get("d1_bias") in ("bullish", "bearish") and side in ("BUY", "SELL"):
        d1_match = (side == "BUY" and market["d1_bias"] == "bullish") or (side == "SELL" and market["d1_bias"] == "bearish")
        d1_conflict = not d1_match
        confidence = min(96.0, confidence + (5.0 if d1_match else -4.0))
    confidence = round(max(5.0, confidence), 1)

    analysis_id = uuid.uuid4().hex[:12]
    now = storage.now_iso()
    plan_id = "plan_" + uuid.uuid4().hex[:10]
    if save_chart and image_url.startswith("/api/"):
        # L'image est déjà enregistrée par l'appelant ; on garde l'URL fournie.
        pass

    if side in ("BUY", "SELL"):
        plan = build_plan_from_setup(
            side=side, entry=float(f["close"]),
            atr_price=float(f["atr"]), balance=paper_balance, cfg=cfg,
            confidence=confidence, now=datetime.now(timezone.utc),
            allow_outside_session=True, source="vision",
        )
        plan["actionable"] = bool(confidence >= 55 and side in ("BUY", "SELL"))
        plan["setup_status"] = status
        plan["summary"] = ("Signal de vente validé par la lecture du graphique." if side == "SELL"
                           else "Signal d'achat validé par la lecture du graphique.") if status == "valid" else "Setup en formation : attends la confirmation du retournement RSI."
        if not plan["actionable"]:
            plan["warnings"].append("Score de confluence inférieur à 55 : exécution déconseillée.")
    else:
        plan = {
            "side": "WAIT", "bias": "WAIT", "entry": None, "sl": None, "tp": None,
            "sl_pips": None, "tp_pips": None, "rr": None, "atr_pips": f["atr_pips"],
            "volume": 0.0, "risk_usd": 0.0, "risk_pct_actual": 0.0,
            "risk_budget_usd": round(paper_balance * cfg.risk_pct / 100.0, 4),
            "margin_usd": 0.0, "margin_pct": 0.0, "confidence": confidence,
            "levels": [], "checks": [], "decision": "blocked",
            "blocking": [{"key": "setup", "label": "Setup", "status": "fail",
                          "detail": "Aucun alignement tendance + repli + retournement."}],
            "warnings": ["Aucun trade proposé : la stratégie demande de rester à l'écart."],
            "session": sess, "session_open": sess["is_open"], "source": "vision",
            "generated_at": now, "actionable": False, "setup_status": "wait",
            "summary": "Aucun setup exploitable sur cette capture.",
        }

    checklist = _strategy_checklist(vision, side, market)
    vision_public = {k: v for k, v in vision.items() if k != "_session"}
    plan.update({
        "id": plan_id,
        "analysis_id": analysis_id,
        "created_at": now,
        "remaining_checks": checklist,
        "rationale": _rationale(vision, side),
        "status": status if side in ("BUY", "SELL") else "wait",
        "vision_confidence": vision["confidence_vision"],
        "d1_confluence": "match" if d1_match else ("conflit" if d1_conflict else "inconnu"),
    })

    warnings = list(vision_public.get("warnings", []))
    if d1_conflict:
        warnings.append(f"Conflit avec le régime D1 actuel ({market['d1_bias']}) : prudence.")
    plan["warnings"] = list(dict.fromkeys(plan.get("warnings", []) + warnings))

    result = {
        "id": analysis_id,
        "created_at": now,
        "image_url": image_url,
        "vision": vision_public,
        "plan": plan,
        "market_context": market,
        "sidebar": {
            "balance": round(paper_balance, 2),
            "risk_budget_usd": round(paper_balance * cfg.risk_pct / 100.0, 2),
            "starting_balance": cfg.initial_balance,
        },
    }
    plan["analysis_id"] = analysis_id
    storage.store_plan(plan)
    storage.add_analysis_summary({
        "id": analysis_id, "time": now, "side": side, "status": status,
        "entry": f["close"], "sl": plan.get("sl"), "tp": plan.get("tp"),
        "confidence": confidence, "image_url": image_url, "plan_id": plan_id,
        "setup_status": plan.get("setup_status"),
    })
    return result


def analyze_upload(
    data: bytes,
    *,
    cfg: StrategyConfig = DEFAULT_CONFIG,
    market_service: MarketDataService | None = None,
    manual_current_price: float | None = None,
    manual_amplitude_pips: float | None = None,
    ext: str = "png",
) -> dict[str, Any]:
    market_service = market_service or MarketDataService()
    _load_image(data)  # valide avant d'écrire sur disque
    filename = storage.save_chart(data, ext)
    image_url = f"/api/charts/{filename}"
    return _base_result(
        image_bytes=data, image_url=image_url, cfg=cfg, market_service=market_service,
        manual_current_price=manual_current_price, manual_amplitude_pips=manual_amplitude_pips,
        save_chart=False, filename_ext=ext,
    )


def analyze_demo(
    *,
    cfg: StrategyConfig = DEFAULT_CONFIG,
    market_service: MarketDataService | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    root = root or Path(__file__).resolve().parent
    demo_path = root / "static" / "img" / "demo-chart.png"
    data = demo_path.read_bytes()
    market_service = market_service or MarketDataService()
    return _base_result(
        image_bytes=data, image_url="/static/img/demo-chart.png", cfg=cfg,
        market_service=market_service, save_chart=False, filename_ext="png",
    )
