"""Tests de l'API locale, des actifs statiques et des validations."""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DEMO_CHART = ROOT / "sillage" / "static" / "img" / "demo-chart.png"


def test_index_static_assets_and_security_headers(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "SILLAGE" in page.text
    assert "js/views-exec.js" in page.text
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["referrer-policy"] == "no-referrer"
    csp = page.headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "default-src 'self'" in csp

    for path in (
        "/static/styles.css",
        "/static/js/core.js",
        "/static/js/charts.js",
        "/static/js/views.js",
        "/static/js/views-exec.js",
        "/static/js/actions.js",
        "/static/img/logo.svg",
        "/static/img/demo-chart.png",
    ):
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert resp.headers["x-content-type-options"] == "nosniff"

    favicon = client.get("/favicon.ico")
    assert favicon.status_code == 200
    assert "image/svg+xml" in favicon.headers["content-type"]


def test_health_config_market_account_journal(client, monkeypatch):
    health = client.get("/api/health").json()
    assert health["ok"] is True
    assert health["name"] == "SILLAGE"
    assert health["status"] == "ready"
    assert health["offline"] is True

    config = client.get("/api/config").json()
    assert config["strategy"]["symbol"] == "EURUSDm"
    assert config["strategy"]["display_symbol"] == "EUR/USD"
    assert config["strategy"]["initial_balance"] == 20.0
    assert config["data_dir"].endswith("/data")
    execution = config["execution"]
    assert execution["mode"] == "paper"
    assert execution["symbol"] == "EURUSDm"
    assert execution["token_set"] is False
    assert execution["confirm_phrase"] == "EXECUTER"
    assert execution["modes"] == ["paper", "live"]
    assert execution["paper_starting_balance"] == 20.0
    assert "bridge_token" not in execution
    assert client.get("/api/config").headers["cache-control"] == "no-store"

    market = client.get("/api/market").json()
    assert market["symbol"] == "EUR/USD"
    assert market["mt5_symbol"] == "EURUSDm"
    assert market["source"] == "bundled"
    assert market["source_label"] == "Données embarquées (démo)"
    assert market["price"] == 1.07021
    assert market["d1_bias"] == "bearish"
    assert market["h1_bias"] == "bearish"
    assert market["session"]["is_open"] in (True, False)
    assert isinstance(market["spark"], list)

    account = client.get("/api/account").json()
    assert account["mode"] == "paper"
    assert account["balance"] == 20.0
    assert account["equity"] == 20.0
    assert account["open_positions"] == []
    assert account["limits"] == {
        "risk_pct": 1.0, "max_daily_loss_pct": 3.0,
        "max_trades_per_day": 2, "max_losses_per_day": 2,
    }
    assert account["risk_budget_usd"] == 0.2
    assert account["paper"]["balance"] == 20.0
    assert account["live"]["balance"] is None
    assert "market_price" in account

    journal = client.get("/api/journal").json()
    assert journal["trades"] == []
    assert journal["open_positions"] == []
    assert journal["stats"]["total_trades"] == 0
    assert journal["equity"][0]["balance"] == 20.0


def test_demo_analysis_returns_reference_plan(client):
    resp = client.post("/api/analyze/demo")
    assert resp.status_code == 200
    data = resp.json()
    plan = data["plan"]
    assert data["image_url"] == "/static/img/demo-chart.png"
    assert plan["side"] == "SELL"
    assert plan["entry"] == 1.07
    assert plan["sl"] == 1.07173
    assert plan["tp"] == 1.06655
    assert plan["sl_pips"] == 17.25
    assert plan["tp_pips"] == 34.5
    assert plan["atr_pips"] == 11.5
    assert plan["rr"] == 2.0
    assert plan["volume"] == 0.11
    assert plan["risk_usd"] == 0.1903
    assert plan["risk_pct_actual"] == 0.952
    assert plan["risk_budget_usd"] == 0.2
    assert plan["margin_usd"] == 0.2354
    assert plan["margin_pct"] == 1.18
    assert plan["confidence"] == 83.0
    assert plan["decision"] == "approved"
    assert plan["actionable"] is True
    assert plan["setup_status"] == "valid"
    assert plan["status"] == "valid"
    assert plan["d1_confluence"] == "match"
    assert plan["source"] == "vision"
    assert plan["id"].startswith("plan_")
    assert plan["analysis_id"] == data["id"]
    assert [lv["key"] for lv in plan["levels"]] == ["entry", "sl", "tp"]
    assert len(plan["checks"]) == 13
    assert all(c["status"] == "pass" for c in plan["checks"])
    assert len(plan["remaining_checks"]) == 7
    labels = [c["label"] for c in plan["remaining_checks"]]
    assert "Tendance H1 (EMA 50/200)" in labels
    assert "Régime D1 (EMA 200)" in labels
    assert "Structure de marché" in labels
    assert any(c["label"] == "Structure de marché" and c["status"] == "warn" for c in plan["remaining_checks"])
    assert len(plan["rationale"]) >= 4
    assert any("Niveaux déduits de la capture" in w for w in plan["warnings"])

    vision = data["vision"]
    assert vision["pair"] == "EUR/USD"
    assert vision["timeframe"] == "H1"
    assert vision["bars_detected"] == 110
    assert vision["direction"] == "SELL"
    assert vision["scale"]["source"] == "ocr"
    assert vision["features"]["close"] == 1.07
    assert vision["features"]["atr_pips"] == pytest.approx(11.49, abs=0.05)
    assert data["market_context"]["price"] == 1.07021
    assert data["market_context"]["d1_bias"] == "bearish"
    assert data["sidebar"]["balance"] == 20.0
    assert data["sidebar"]["risk_budget_usd"] == 20.0 * 0.01

    journal = client.get("/api/journal").json()
    assert len(journal["analyses"]) == 1
    summary = journal["analyses"][0]
    assert summary["plan_id"] == plan["id"]
    assert summary["side"] == "SELL"
    assert summary["confidence"] == 83.0
    assert summary["status"] == "valid"


def test_upload_analysis_stores_chart_and_serves_it(client):
    data = DEMO_CHART.read_bytes()
    resp = client.post(
        "/api/analyze",
        files={"file": ("capture.png", data, "image/png")},
        data={"manual_current_price": "1.07", "manual_amplitude_pips": "60"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    plan = body["plan"]
    assert body["image_url"].startswith("/api/charts/chart_")
    assert body["image_url"].endswith(".png")
    assert plan["side"] == "SELL"
    assert plan["entry"] == 1.07
    assert plan["sl"] == 1.07173
    assert plan["tp"] == 1.06655
    assert plan["volume"] == 0.11
    assert len(plan["checks"]) == 13
    assert body["vision"]["scale"]["source"] == "ocr+manuel"

    served = client.get(body["image_url"])
    assert served.status_code == 200
    assert served.headers["content-type"] == "image/png"
    assert served.content == data
    name = body["image_url"].rsplit("/", 1)[-1]
    charts_dir = Path(client.get("/api/config").json()["data_dir"]) / "charts"
    assert (charts_dir / name).is_file()

    # Sans repères manuels, l'analyse hors ligne s'ancre sur le prix marché embarqué.
    auto = client.post(
        "/api/analyze",
        files={"file": ("capture2.png", data, "image/png")},
    )
    assert auto.status_code == 200
    assert auto.json()["plan"]["side"] == "SELL"
    assert auto.json()["image_url"] != body["image_url"]


def test_upload_rejects_invalid_image_and_manual_bounds(client):
    bad = client.post(
        "/api/analyze",
        files={"file": ("capture.png", b"not an image", "image/png")},
    )
    assert bad.status_code == 422
    assert bad.json()["ok"] is False

    data = DEMO_CHART.read_bytes()
    high_price = client.post(
        "/api/analyze",
        files={"file": ("capture.png", data, "image/png")},
        data={"manual_current_price": "9999"},
    )
    assert high_price.status_code == 422
    assert "hors limites" in high_price.json()["detail"].lower()

    low_amp = client.post(
        "/api/analyze",
        files={"file": ("capture.png", data, "image/png")},
        data={"manual_amplitude_pips": "1"},
    )
    assert low_amp.status_code == 422


def test_backtest_endpoint_reference_and_custom_spread(client):
    resp = client.post("/api/backtest", json={})
    assert resp.status_code == 200
    data = resp.json()
    s = data["stats"]
    assert s["final_balance"] == 21.76
    assert s["total_return_pct"] == 8.78
    assert s["trades"] == 74
    assert s["win_rate_pct"] == 41.9
    assert s["profit_factor"] == 1.22
    assert s["max_drawdown_pct"] == 13.88
    assert s["max_consecutive_losses"] == 8
    assert s["skipped_signals"] == 0
    assert s["source"] == "bundled"
    assert data["source_label"] == "Données embarquées (démo)"
    assert data["inputs"] == {
        "initial_balance": 20.0, "risk_pct": 1.0, "spread_pips": 1.2,
        "slip_pips": 0.2, "tp_r_multiple": 2.0, "sl_atr_mult": 1.5,
        "use_d1_filter": True, "use_lot_rounding": True,
    }
    assert len(data["trades"]) == 74
    assert len(data["equity_curve"]) == 75
    assert len(data["sensitivity"]) == 3
    assert data["monte_carlo"]["paths"] == 2000
    assert data["monte_carlo"]["probability_profit_pct"] == 74.7
    assert set(data["by_reason"]) == {"tp", "sl", "friday_close"}
    assert set(data["yearly"]) == {"2024", "2025", "2026"}

    cheap = client.post("/api/backtest", json={"spread_pips": 0.8})
    assert cheap.status_code == 200
    stats = cheap.json()["stats"]
    assert round(stats["total_return_pct"], 2) == 10.6
    assert stats["profit_factor"] == 1.27
    assert cheap.json()["inputs"]["spread_pips"] == 0.8

    invalid_balance = client.post("/api/backtest", json={"initial_balance": 5})
    assert invalid_balance.status_code == 422
    invalid_spread = client.post("/api/backtest", json={"spread_pips": 50})
    assert invalid_spread.status_code == 422


def test_execution_settings_validation_and_no_token_leak(client):
    defaults = client.get("/api/execution/settings").json()
    assert defaults["mode"] == "paper"
    assert defaults["bridge_url"] == "http://127.0.0.1:8787"
    assert defaults["symbol"] == "EURUSDm"
    assert defaults["token_set"] is False
    assert defaults["confirm_phrase"] == "EXECUTER"
    assert "bridge_token" not in defaults

    remote = client.put("/api/execution/settings", json={"bridge_url": "http://192.168.1.20:8787"})
    assert remote.status_code == 422
    assert remote.json()["ok"] is False
    assert "local" in remote.json()["detail"].lower()

    https = client.put("/api/execution/settings", json={"bridge_url": "https://127.0.0.1:8787"})
    assert https.status_code == 422

    bad_mode = client.put("/api/execution/settings", json={"mode": "turbo"})
    assert bad_mode.status_code == 422

    bad_symbol = client.put("/api/execution/settings", json={"symbol": "bad symbol!"})
    assert bad_symbol.status_code == 422
    empty_symbol = client.put("/api/execution/settings", json={"symbol": ""})
    assert empty_symbol.status_code == 422

    bad_token = client.put("/api/execution/settings", json={"bridge_token": "abc\ndef"})
    assert bad_token.status_code == 422

    saved = client.put(
        "/api/execution/settings",
        json={
            "mode": "live",
            "bridge_url": "http://localhost:8787/",
            "bridge_token": "secret-token-123",
            "symbol": "EURUSDm",
        },
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["mode"] == "live"
    assert body["bridge_url"] == "http://localhost:8787"
    assert body["token_set"] is True
    assert body["symbol"] == "EURUSDm"
    assert "bridge_token" not in body
    assert "secret-token-123" not in saved.text

    reread = client.get("/api/execution/settings").json()
    assert reread["token_set"] is True
    assert "bridge_token" not in reread

    # La casse du symbole MT5 est préservée (EURUSDm ≠ EURUSDM).
    lowered = client.put("/api/execution/settings", json={"symbol": "eurusdm"})
    assert lowered.status_code == 200
    assert lowered.json()["symbol"] == "eurusdm"

    cleared = client.put(
        "/api/execution/settings",
        json={"mode": "paper", "clear_bridge_token": True, "symbol": "EURUSDm"},
    )
    assert cleared.status_code == 200
    assert cleared.json()["mode"] == "paper"
    assert cleared.json()["token_set"] is False
    assert cleared.json()["symbol"] == "EURUSDm"


def test_bridge_test_endpoint_errors(client):
    no_token = client.post("/api/execution/test").json()
    assert no_token["ok"] is False
    assert no_token["reachable"] is False
    assert "jeton" in no_token["message"].lower()

    client.put(
        "/api/execution/settings",
        json={"bridge_url": "http://127.0.0.1:9", "bridge_token": "some-token"},
    )
    unreachable = client.post("/api/execution/test").json()
    assert unreachable["ok"] is False
    assert unreachable["reachable"] is False
    assert unreachable["mt5_connected"] is False
    assert "injoignable" in unreachable["message"].lower()
    assert isinstance(unreachable["latency_ms"], int)


def test_unknown_routes_plans_and_chart_traversal(client):
    assert client.get("/api/does-not-exist").status_code == 404

    chart = client.get("/api/charts/missing.png")
    assert chart.status_code == 404
    assert chart.json()["ok"] is False
    traversal = client.get("/api/charts/..%2Fstate.json")
    assert traversal.status_code == 404
    plain_traversal = client.get("/api/charts/state.json")
    assert plain_traversal.status_code == 404

    unknown_plan = client.post("/api/execute", json={"plan_id": "plan_inconnu"})
    assert unknown_plan.status_code == 404
    assert unknown_plan.json()["ok"] is False
    assert "introuvable" in unknown_plan.json()["detail"].lower()

    short_plan = client.post("/api/execute", json={"plan_id": "x"})
    assert short_plan.status_code == 422

    unknown_ticket = client.post("/api/positions/P-999999/close")
    assert unknown_ticket.status_code == 404
    assert unknown_ticket.json()["ok"] is False

    reset = client.post("/api/account/reset")
    assert reset.status_code == 200
    assert reset.json()["ok"] is True
    assert reset.json()["account"]["balance"] == 20.0
