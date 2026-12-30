"""Application web locale SILLAGE (FastAPI + interface statique).

Tout reste sur 127.0.0.1 : aucune donnée ne quitte la machine en dehors des
requêtes de cours publics (Yahoo Finance) et, en mode réel uniquement, du pont
MT5 local configuré par l'utilisateur.
"""
from __future__ import annotations

import logging
import mimetypes
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, Query, Request, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, analysis, execution, storage
from .backtest import run_backtest
from .chart_vision import VisionError
from .market_data import MarketDataService, get_market_service
from .strategy import DEFAULT_CONFIG, config_public

logger = logging.getLogger("sillage")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

PACKAGE_DIR = Path(__file__).resolve().parent
STATIC_DIR = PACKAGE_DIR / "static"

app = FastAPI(
    title="SILLAGE — Trading Desk",
    version=__version__,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
# Compression des réponses texte (JS/CSS/JSON) : utile sur mobile et accès distant lent.
app.add_middleware(GZipMiddleware, minimum_size=500)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; script-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'",
    )
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def _error(message: str, status_code: int, details: dict[str, Any] | None = None) -> JSONResponse:
    payload: dict[str, Any] = {"ok": False, "detail": message}
    if details:
        payload["details"] = details
    return JSONResponse(status_code=status_code, content=payload)


@app.exception_handler(execution.ExecutionError)
async def _execution_error_handler(_: Request, exc: execution.ExecutionError) -> JSONResponse:
    return _error(exc.message, exc.status_code, exc.details)


# ---------------------------------------------------------------------------
# Pages et santé
# ---------------------------------------------------------------------------

@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"), media_type="text/html; charset=utf-8",
                        headers={"Cache-Control": "no-cache"})


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "img" / "favicon.svg"), media_type="image/svg+xml")


@app.get("/api/health")
def api_health() -> dict[str, Any]:
    service = get_market_service()
    return {
        "ok": True,
        "name": "SILLAGE",
        "version": __version__,
        "status": "ready",
        "offline": bool(service.offline),
        "time": storage.now_iso(),
    }


@app.get("/api/config")
def api_config() -> dict[str, Any]:
    return {
        "strategy": config_public(DEFAULT_CONFIG),
        "execution": execution.get_execution_settings(),
        "data_dir": str(storage.data_dir()),
        "version": __version__,
    }


@app.get("/api/market")
def api_market(refresh: bool = Query(False)) -> dict[str, Any]:
    service = get_market_service()
    try:
        if refresh:
            service.frames(force_refresh=True)
        return service.snapshot()
    except Exception as exc:  # pragma: no cover - filet de sécurité réseau
        logger.exception("Snapshot marché indisponible")
        return {"error": "market_unavailable", "detail": str(exc)[:160]}


# ---------------------------------------------------------------------------
# Analyse d'une capture
# ---------------------------------------------------------------------------

MAX_UPLOAD_BYTES = analysis.MAX_UPLOAD_BYTES


@app.post("/api/analyze")
async def api_analyze(
    file: UploadFile = File(...),
    manual_current_price: float | None = Form(None),
    manual_amplitude_pips: float | None = Form(None),
) -> Any:
    if manual_current_price is not None and not (0.2 <= manual_current_price <= 5000.0):
        return _error("Prix courant manuel hors limites (0,2 à 5000).", 422)
    if manual_amplitude_pips is not None and not (5.0 <= manual_amplitude_pips <= 5000.0):
        return _error("Amplitude manuelle hors limites (5 à 5000 pips).", 422)
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        return _error("Image trop lourde : 8 Mo maximum.", 413)
    name = (file.filename or "capture.png").lower()
    ext = name.rsplit(".", 1)[-1] if "." in name else "png"
    if ext in ("jpeg", "jpg"):
        ext = "jpg"
    elif ext not in ("png", "webp"):
        ext = "png"
    try:
        result = analysis.analyze_upload(
            data, cfg=DEFAULT_CONFIG, market_service=get_market_service(),
            manual_current_price=manual_current_price, manual_amplitude_pips=manual_amplitude_pips,
            ext=ext,
        )
        return result
    except VisionError as exc:
        return _error(str(exc), 422)
    except Exception:
        logger.exception("Échec de l'analyse de capture")
        return _error("Analyse impossible : réessaie avec une capture plus nette du graphique.", 500)


@app.post("/api/analyze/demo")
def api_analyze_demo() -> Any:
    try:
        # Le contexte marché de la démo est volontairement figé sur les données
        # embarquées, cohérentes avec la capture de démonstration.
        return analysis.analyze_demo(cfg=DEFAULT_CONFIG, market_service=MarketDataService(offline=True))
    except VisionError as exc:
        return _error(str(exc), 422)
    except Exception:
        logger.exception("Échec de l'analyse de démonstration")
        return _error("Analyse de démonstration impossible.", 500)


@app.get("/api/charts/{name}")
def api_chart(name: str) -> Any:
    path = storage.chart_path(name)
    if path is None:
        return _error("Capture introuvable.", 404)
    media_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return FileResponse(str(path), media_type=media_type, headers={"Cache-Control": "private, max-age=3600"})


# ---------------------------------------------------------------------------
# Backtest
# ---------------------------------------------------------------------------

class BacktestRequest(BaseModel):
    initial_balance: float = Field(default=20.0, ge=20.0, le=100000.0)
    risk_pct: float = Field(default=1.0, ge=0.25, le=3.0)
    spread_pips: float = Field(default=1.2, ge=0.2, le=5.0)
    slip_pips: float = Field(default=0.2, ge=0.0, le=2.0)
    tp_r_multiple: float = Field(default=2.0, ge=1.0, le=4.0)
    sl_atr_mult: float = Field(default=1.5, ge=0.5, le=3.0)
    use_d1_filter: bool = True
    use_lot_rounding: bool = True


@app.post("/api/backtest")
def api_backtest(req: BacktestRequest) -> Any:
    cfg = replace(
        DEFAULT_CONFIG,
        initial_balance=req.initial_balance,
        risk_pct=req.risk_pct,
        spread_pips=req.spread_pips,
        slip_pips=req.slip_pips,
        tp_r_multiple=req.tp_r_multiple,
        sl_atr_mult=req.sl_atr_mult,
        use_d1_filter=req.use_d1_filter,
    )
    try:
        service = get_market_service()
        h1, d1, source, _ = service.frames()
        result = run_backtest(
            h1, d1, cfg, use_lot_rounding=req.use_lot_rounding,
            include_sensitivity=True, include_monte_carlo=True,
            source=source,
        )
        result["source_label"] = "Yahoo Finance (live)" if source == "live" else "Données embarquées (démo)"
        result["inputs"] = req.model_dump()
        return result
    except Exception:
        logger.exception("Échec du backtest")
        return _error("Backtest impossible pour le moment.", 500)


# ---------------------------------------------------------------------------
# Exécution, compte, journal
# ---------------------------------------------------------------------------

class ExecuteRequest(BaseModel):
    plan_id: str = Field(min_length=3, max_length=64)
    confirm: bool = False
    phrase: str = ""


class SettingsRequest(BaseModel):
    mode: str | None = None
    bridge_url: str | None = None
    bridge_token: str | None = None
    clear_bridge_token: bool = False
    symbol: str | None = None


@app.get("/api/account")
def api_account() -> dict[str, Any]:
    return execution.account_view()


@app.post("/api/account/reset")
def api_account_reset() -> dict[str, Any]:
    return execution.reset_paper()


@app.post("/api/execute")
def api_execute(req: ExecuteRequest) -> Any:
    return execution.execute_plan(req.plan_id, confirm=req.confirm, phrase=req.phrase)


@app.post("/api/positions/{ticket}/close")
def api_close_position(ticket: str) -> Any:
    return execution.close_position(ticket)


@app.get("/api/execution/settings")
def api_execution_settings() -> dict[str, Any]:
    return execution.get_execution_settings()


@app.put("/api/execution/settings")
def api_execution_settings_update(req: SettingsRequest) -> Any:
    return execution.update_execution_settings(req.model_dump())


@app.post("/api/execution/test")
def api_execution_test() -> dict[str, Any]:
    return execution.test_bridge()


@app.get("/api/journal")
def api_journal(limit: int = Query(200, ge=1, le=500)) -> dict[str, Any]:
    return execution.journal(limit=limit)
