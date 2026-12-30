"""Tests du pont local MetaTrader 5 (broker simulé + garde-fous)."""
from __future__ import annotations

import importlib.util

import httpx
import pytest

TOKEN = "test-token"
AUTH = {"X-Sillage-Token": TOKEN}


@pytest.fixture
def http(sim_bridge):
    with httpx.Client(base_url=sim_bridge["url"], trust_env=False, timeout=5) as client:
        yield client


def test_bridge_requires_valid_token(http):
    assert http.get("/health").status_code == 401
    assert http.get("/health", headers={"X-Sillage-Token": "wrong"}).status_code == 401
    assert http.get("/health", headers={"Authorization": "Bearer wrong"}).status_code == 401
    denied = http.post("/order", json={"side": "SELL", "volume": 0.11})
    assert denied.status_code == 401
    assert denied.json()["ok"] is False

    by_header = http.get("/health", headers=AUTH)
    assert by_header.status_code == 200
    by_bearer = http.get("/health", headers={"Authorization": f"Bearer {TOKEN}"})
    assert by_bearer.status_code == 200


def test_bridge_health_account_quote(http):
    health = http.get("/health", headers=AUTH).json()
    assert health["ok"] is True
    assert health["service"] == "sillage-mt5-bridge"
    assert health["mode"] == "simulate"
    assert health["mt5_connected"] is True
    assert health["terminal"]["company"] == "SILLAGE Simulate"
    assert health["terminal"]["trade_allowed"] is True

    account = http.get("/account?symbol=EURUSDm", headers=AUTH).json()["account"]
    assert account["symbol"] == "EURUSDm"
    assert account["balance"] == 20.0
    assert account["equity"] == 20.0
    assert account["pip_value_per_lot"] == 0.1
    assert account["contract_size"] == 1000.0
    assert account["min_lot"] == 0.01
    assert account["lot_step"] == 0.01
    assert account["leverage"] == 500
    assert account["currency"] == "USD"

    quote = http.get("/quote?symbol=EURUSDm", headers=AUTH).json()
    assert quote["ok"] is True
    assert quote["symbol"] == "EURUSDm"
    assert quote["bid"] == 1.07
    assert quote["ask"] == 1.07012
    assert quote["spread_pips"] == 1.2

    positions = http.get("/positions?symbol=EURUSDm", headers=AUTH).json()
    assert positions == {"ok": True, "positions": []}


def test_bridge_order_positions_close_flow(http):
    order = http.post("/order", headers=AUTH, json={
        "symbol": "EURUSDm", "side": "SELL", "volume": 0.11,
        "sl": 1.07173, "tp": 1.06655, "comment": "SILLAGE test",
    })
    assert order.status_code == 200, order.text
    data = order.json()
    assert data["ok"] is True
    assert data["ticket"] == 100001
    assert data["price"] == 1.07
    assert data["volume"] == 0.11
    assert data["retcode"] == 10009

    positions = http.get("/positions?symbol=EURUSDm", headers=AUTH).json()["positions"]
    assert len(positions) == 1
    pos = positions[0]
    assert pos["ticket"] == 100001
    assert pos["symbol"] == "EURUSDm"
    assert pos["side"] == "SELL"
    assert pos["volume"] == 0.11
    assert pos["price_open"] == 1.07
    assert pos["sl"] == 1.07173
    assert pos["tp"] == 1.06655
    assert pos["profit"] == -0.0132

    # Le symbole est sensible à la casse : EURUSDM n'est pas EURUSDm.
    assert http.get("/positions?symbol=EURUSDM", headers=AUTH).json()["positions"] == []
    all_positions = http.get("/positions", headers=AUTH).json()["positions"]
    assert len(all_positions) == 1

    account = http.get("/account?symbol=EURUSDm", headers=AUTH).json()["account"]
    assert account["balance"] == 20.0
    assert account["equity"] == 19.9868

    closed = http.post("/close", headers=AUTH, json={"ticket": 100001})
    assert closed.status_code == 200, closed.text
    cdata = closed.json()
    assert cdata["ok"] is True
    assert cdata["ticket"] == 100001
    assert cdata["close_price"] == 1.07012
    assert cdata["volume"] == 0.11
    assert cdata["profit"] == -0.0132

    after = http.get("/account?symbol=EURUSDm", headers=AUTH).json()["account"]
    assert after["balance"] == 19.9868
    assert after["equity"] == 19.9868
    assert http.get("/positions?symbol=EURUSDm", headers=AUTH).json()["positions"] == []

    again = http.post("/close", headers=AUTH, json={"ticket": 100001})
    assert again.status_code == 400
    assert again.json()["ok"] is False
    assert "introuvable" in again.json()["error"].lower()


def test_bridge_buy_order_and_validation(http):
    buy = http.post("/order", headers=AUTH, json={
        "symbol": "EURUSDm", "side": "BUY", "volume": 0.11,
        "sl": 1.06827, "tp": 1.07345,
    })
    assert buy.status_code == 200
    assert buy.json()["price"] == 1.07012
    positions = http.get("/positions?symbol=EURUSDm", headers=AUTH).json()["positions"]
    assert len(positions) == 1
    assert positions[0]["side"] == "BUY"
    assert positions[0]["profit"] == -0.0132  # valorisée au bid 1,07
    closed = http.post("/close", headers=AUTH, json={"ticket": buy.json()["ticket"]})
    assert closed.status_code == 200
    assert closed.json()["close_price"] == 1.07
    assert closed.json()["profit"] == -0.0132

    cases = [
        ({"symbol": "EURUSDm", "side": "HOLD", "volume": 0.11}, "side"),
        ({"symbol": "EURUSDm", "side": "SELL", "volume": 0.001}, "Volume"),
        ({"symbol": "EURUSDm", "side": "SELL", "volume": 0.11, "sl": 1.06}, "Stop loss"),
        ({"symbol": "EURUSDm", "side": "SELL", "volume": 0.11, "tp": 1.08}, "Take profit"),
        ({"symbol": "EURUSDm", "side": "BUY", "volume": 0.11, "sl": 1.08}, "Stop loss"),
        ({"symbol": "EURUSDm", "side": "BUY", "volume": 0.11, "tp": 1.06}, "Take profit"),
        ({"symbol": "EURUSDm", "side": "SELL", "volume": "abc"}, "invalides"),
    ]
    for payload, fragment in cases:
        resp = http.post("/order", headers=AUTH, json=payload)
        assert resp.status_code == 400, payload
        assert resp.json()["ok"] is False
        assert fragment.lower() in resp.json()["error"].lower(), resp.json()

    missing_ticket = http.post("/close", headers=AUTH, json={})
    assert missing_ticket.status_code == 400
    assert "ticket" in missing_ticket.json()["error"].lower()

    bad_json = http.post(
        "/order", content=b"{pas du json",
        headers={**AUTH, "Content-Type": "application/json"},
    )
    assert bad_json.status_code == 400
    assert "json" in bad_json.json()["error"].lower()

    assert http.get("/unknown", headers=AUTH).status_code == 404
    assert http.post("/unknown", headers=AUTH, json={}).status_code == 404

    # Aucun ordre invalide n'a été enregistré.
    assert http.get("/positions", headers=AUTH).json()["positions"] == []


def test_mt5_broker_requires_windows_package(bridge_module):
    if importlib.util.find_spec("MetaTrader5") is not None:
        pytest.skip("MetaTrader5 est installé dans cet environnement.")
    with pytest.raises(bridge_module.BrokerError) as exc:
        bridge_module.MT5Broker("EURUSDm")
    message = str(exc.value)
    assert "MetaTrader5" in message or "introuvable" in message
