"""Tests de l'exécution : simulation papier, pont MT5 réel (simulé), journal."""
from __future__ import annotations

from datetime import datetime, timezone

import httpx
import pytest

from sillage import execution, storage
from sillage.strategy import build_plan_from_setup

NOW = datetime(2026, 12, 30, 10, 0, tzinfo=timezone.utc)   # mercredi, session ouverte
SUNDAY = datetime(2026, 12, 27, 10, 0, tzinfo=timezone.utc)


def new_demo_plan():
    from sillage import analysis
    from sillage.market_data import MarketDataService

    return analysis.analyze_demo(market_service=MarketDataService(offline=True))["plan"]


def configure_live(sim_bridge, symbol="EURUSDm"):
    return execution.update_execution_settings({
        "mode": "live",
        "bridge_url": sim_bridge["url"],
        "bridge_token": sim_bridge["token"],
        "symbol": symbol,
    })


def fail_keys(checks):
    return {c["key"] for c in checks if c["status"] == "fail"}


# ---------------------------------------------------------------------------
# Simulation papier
# ---------------------------------------------------------------------------

def test_paper_execute_close_journal_reset(demo_analysis):
    plan = demo_analysis["plan"]
    assert execution.account_view(now=NOW)["open_positions"] == []

    res = execution.execute_plan(plan["id"], now=NOW)
    assert res["ok"] is True
    assert res["mode"] == "paper"
    assert res["ticket"] == "P-000001"
    assert res["auto_closed"] == []
    assert res["trade"] is None
    assert res["risk"]["decision"] == "approved"
    assert len(res["checks"]) == 13
    assert all(c["status"] == "pass" for c in res["checks"])
    assert res["warnings"] == []
    assert "P-000001" in res["message"]
    pos = res["position"]
    assert pos["symbol"] == "EURUSDm"
    assert pos["side"] == "SELL"
    assert pos["lots"] == 0.11
    assert pos["entry"] == 1.07
    assert pos["sl"] == 1.07173
    assert pos["tp"] == 1.06655
    assert pos["risk_usd"] == 0.1903
    assert pos["floating_usd"] == -0.0231  # valorisée au prix marché 1,07021
    assert res["plan"]["executed"] is True
    assert res["plan"]["executed_mode"] == "paper"
    assert res["plan"]["ticket"] == "P-000001"
    assert res["account"]["mode"] == "paper"
    assert res["account"]["balance"] == 20.0
    assert res["account"]["equity"] == 19.9769
    assert len(res["account"]["open_positions"]) == 1

    stored = storage.get_plan(plan["id"])
    assert stored["executed"] is True
    assert stored["executed_mode"] == "paper"
    assert stored["ticket"] == "P-000001"

    account = execution.account_view(now=NOW)
    assert account["balance"] == 20.0
    assert account["floating_usd"] == -0.0231
    assert account["equity"] == 19.9769
    assert account["daily"]["trades_today"] == 1
    assert account["daily"]["losses_today"] == 0
    assert account["daily"]["closed_trades_today"] == 0

    journal = execution.journal()
    assert journal["trades"] == []
    assert journal["stats"]["total_trades"] == 0
    assert len(journal["open_positions"]) == 1
    assert journal["open_positions"][0]["ticket"] == "P-000001"
    assert journal["open_positions"][0]["mark_price"] == 1.07021
    assert journal["open_positions"][0]["floating_usd"] == -0.0231
    assert len(journal["equity"]) == 1
    assert journal["equity"][0]["balance"] == 20.0

    closed = execution.close_position("P-000001", now=NOW)
    assert closed["ok"] is True
    assert closed["mode"] == "paper"
    trade = closed["trade"]
    assert trade["ticket"] == "P-000001"
    assert trade["exit"] == 1.07021
    assert trade["pnl_usd"] == -0.0231
    assert trade["r_multiple"] == -0.121
    assert trade["reason"] == "manual"
    assert trade["balance_after"] == 19.9769
    assert closed["account"]["balance"] == 19.9769
    assert closed["account"]["open_positions"] == []
    assert closed["account"]["daily"]["trades_today"] == 1
    assert closed["account"]["daily"]["losses_today"] == 1
    assert closed["account"]["daily"]["closed_trades_today"] == 1
    assert closed["account"]["daily"]["realized_pnl_usd"] == -0.0231

    with pytest.raises(execution.ExecutionError) as exc:
        execution.close_position("P-000001", now=NOW)
    assert exc.value.status_code == 404
    assert "introuvable" in exc.value.message.lower()

    journal = execution.journal()
    assert journal["stats"]["total_trades"] == 1
    assert journal["stats"]["wins"] == 0
    assert journal["stats"]["losses"] == 1
    assert journal["stats"]["net_pnl_usd"] == -0.0231
    assert journal["trades"][0]["ticket"] == "P-000001"
    assert journal["equity"][-1]["balance"] == 19.9769
    assert len(journal["equity"]) == 2
    assert journal["open_positions"] == []

    reset = execution.reset_paper(now=NOW)
    assert reset["ok"] is True
    assert "20" in reset["message"]
    assert reset["account"]["balance"] == 20.0
    assert reset["account"]["open_positions"] == []
    account = execution.account_view(now=NOW)
    assert account["balance"] == 20.0
    assert account["trades_count"] == 0

    journal = execution.journal()
    assert journal["trades"] == []
    assert journal["stats"]["total_trades"] == 0
    assert len(journal["equity"]) == 1
    assert journal["equity"][0]["balance"] == 20.0
    assert any(e["kind"] == "reset" for e in journal["events"])

    # Après réinitialisation, la numérotation des tickets repart de P-000001.
    second = new_demo_plan()
    again = execution.execute_plan(second["id"], now=NOW)
    assert again["ticket"] == "P-000001"


def test_paper_double_execution_is_blocked(demo_analysis):
    plan = demo_analysis["plan"]
    execution.execute_plan(plan["id"], now=NOW)
    with pytest.raises(execution.ExecutionError) as exc:
        execution.execute_plan(plan["id"], now=NOW)
    assert exc.value.status_code == 409
    assert "déjà exécuté" in exc.value.message.lower()


def test_paper_auto_resolves_position_already_beyond_sl():
    plan = build_plan_from_setup(
        side="SELL", entry=1.05, atr_price=0.001, balance=20.0,
        confidence=80.0, now=NOW, source="test",
    )
    plan.update({"id": "plan_test_auto", "actionable": True, "setup_status": "valid"})
    storage.store_plan(plan)
    assert plan["sl"] == 1.0515
    assert plan["tp"] == 1.047

    res = execution.execute_plan("plan_test_auto", now=NOW)
    assert res["ok"] is True
    assert res["ticket"] == "P-000001"
    assert res["position"] is None
    assert len(res["auto_closed"]) == 1
    trade = res["trade"]
    assert trade["reason"] == "sl"
    assert trade["exit"] == 1.0515  # sortie au stop, pas au cours marché
    assert trade["pnl_usd"] == -plan["risk_usd"] == -0.195
    assert "déjà dépassé" in res["message"]
    assert res["account"]["balance"] == 19.805
    assert res["account"]["open_positions"] == []
    assert res["account"]["daily"]["losses_today"] == 1
    assert execution.journal()["stats"]["total_trades"] == 1


def test_paper_outside_session_warns_but_executes(demo_analysis):
    plan = demo_analysis["plan"]
    res = execution.execute_plan(plan["id"], now=SUNDAY)
    assert res["ok"] is True
    assert res["risk"]["decision"] == "approved"
    session_check = next(c for c in res["checks"] if c["key"] == "session")
    assert session_check["status"] == "warn"
    assert any("Hors session" in w for w in res["warnings"])
    assert res["ticket"] == "P-000001"


def test_paper_daily_limits_block_third_trade():
    for expected_ticket in ("P-000001", "P-000002"):
        plan = new_demo_plan()
        res = execution.execute_plan(plan["id"], now=NOW)
        assert res["ticket"] == expected_ticket
        execution.close_position(expected_ticket, now=NOW)

    account = execution.account_view(now=NOW)
    daily = account["daily"]
    assert daily["trades_today"] == 2
    assert daily["losses_today"] == 2
    assert daily["closed_trades_today"] == 2
    assert daily["realized_pnl_usd"] == -0.0462
    assert account["balance"] == 19.9538

    third = new_demo_plan()
    with pytest.raises(execution.ExecutionError) as exc:
        execution.execute_plan(third["id"], now=NOW)
    assert exc.value.status_code == 409
    assert "Risk gate" in exc.value.message
    checks = exc.value.details["checks"]
    failing = fail_keys(checks)
    assert "daily_trades" in failing
    assert "daily_losses" in failing
    assert "one_position" not in failing
    assert exc.value.details["risk"]["decision"] == "blocked"
    assert execution.account_view(now=NOW)["open_positions"] == []


def test_paper_rejects_non_actionable_and_unknown_plans():
    with pytest.raises(execution.ExecutionError) as unknown:
        execution.execute_plan("plan_introuvable", now=NOW)
    assert unknown.value.status_code == 404

    low = build_plan_from_setup(
        side="SELL", entry=1.07, atr_price=0.00115, balance=20.0,
        confidence=40.0, now=NOW,
    )
    low.update({"id": "plan_low_conf", "actionable": True})
    storage.store_plan(low)
    with pytest.raises(execution.ExecutionError) as exc:
        execution.execute_plan("plan_low_conf", now=NOW)
    assert exc.value.status_code == 422
    assert "non exécutable" in exc.value.message.lower()

    wait = dict(low)
    wait.update({"id": "plan_wait", "side": "WAIT", "confidence": 90.0, "actionable": False})
    storage.store_plan(wait)
    with pytest.raises(execution.ExecutionError) as exc2:
        execution.execute_plan("plan_wait", now=NOW)
    assert exc2.value.status_code == 422


# ---------------------------------------------------------------------------
# Mode réel (pont MT5 simulé)
# ---------------------------------------------------------------------------

def test_live_requires_confirmation_phrase_and_token(demo_analysis):
    execution.update_execution_settings({"mode": "live"})
    plan = demo_analysis["plan"]

    with pytest.raises(execution.ExecutionError) as no_confirm:
        execution.execute_plan(plan["id"], now=NOW)
    assert no_confirm.value.status_code == 428
    assert "EXECUTER" in no_confirm.value.message

    with pytest.raises(execution.ExecutionError) as bad_phrase:
        execution.execute_plan(plan["id"], confirm=True, phrase="oui", now=NOW)
    assert bad_phrase.value.status_code == 428

    with pytest.raises(execution.ExecutionError) as no_token:
        execution.execute_plan(plan["id"], confirm=True, phrase="EXECUTER", now=NOW)
    assert no_token.value.status_code == 400
    assert "jeton" in no_token.value.message.lower()
    assert storage.load_state()["live"]["positions"] == []


def test_live_session_price_and_pip_value_guards(sim_bridge, demo_analysis):
    configure_live(sim_bridge)
    plan = demo_analysis["plan"]

    with pytest.raises(execution.ExecutionError) as closed:
        execution.execute_plan(plan["id"], confirm=True, phrase="EXECUTER", now=SUNDAY)
    assert closed.value.status_code == 409
    assert "Ordre réel bloqué" in closed.value.message
    assert closed.value.details["session"]["is_open"] is False

    sim_bridge["broker"].price = 1.10
    with pytest.raises(execution.ExecutionError) as far:
        execution.execute_plan(plan["id"], confirm=True, phrase="EXECUTER", now=NOW)
    assert far.value.status_code == 409
    assert "trop éloigné" in far.value.message.lower()
    assert far.value.details["price_now"] == 1.10
    assert far.value.details["plan_entry"] == 1.07
    sim_bridge["broker"].price = 1.07

    sim_bridge["broker"].pip_value = 1.0
    with pytest.raises(execution.ExecutionError) as pip:
        execution.execute_plan(plan["id"], confirm=True, phrase="EXECUTER", now=NOW)
    assert pip.value.status_code == 409
    assert "Sécurité compte" in pip.value.message
    assert pip.value.details["account"]["pip_value_per_lot"] == 1.0
    sim_bridge["broker"].pip_value = 0.1

    # Aucun ordre n'a été transmis pendant ces refus.
    assert sim_bridge["broker"].positions("EURUSDm") == []
    assert sim_bridge["broker"].next_ticket == 100001
    assert storage.load_state()["live"]["positions"] == []


def test_live_test_bridge_success(sim_bridge):
    configure_live(sim_bridge)
    res = execution.test_bridge()
    assert res["ok"] is True
    assert res["reachable"] is True
    assert res["mt5_connected"] is True
    assert isinstance(res["latency_ms"], int)
    assert res["message"] == "Pont MT5 opérationnel."
    account = res["account"]
    assert account["balance"] == 20.0
    assert account["equity"] == 20.0
    assert account["pip_value_per_lot"] == 0.1
    assert account["contract_size"] == 1000.0
    assert account["leverage"] == 500
    assert account["currency"] == "USD"
    assert account["login"] == 999000
    assert "bridge_token" not in res


def test_live_execute_close_journal_and_case_sensitive_symbol(sim_bridge, demo_analysis):
    configure_live(sim_bridge)
    plan = demo_analysis["plan"]

    res = execution.execute_plan(plan["id"], confirm=True, phrase="EXECUTER", now=NOW)
    assert res["ok"] is True
    assert res["mode"] == "live"
    assert res["ticket"] == "L-100001"
    assert len(res["checks"]) == 13
    assert all(c["status"] == "pass" for c in res["checks"])
    assert res["risk"]["decision"] == "approved"
    assert res["order"]["ticket"] == 100001
    assert res["order"]["price"] == 1.07
    assert res["order"]["volume"] == 0.11
    assert res["order"]["retcode"] == 10009
    assert "L-100001" in res["message"]
    pos = res["position"]
    assert pos["symbol"] == "EURUSDm"
    assert pos["side"] == "SELL"
    assert pos["lots"] == 0.11
    assert pos["entry"] == 1.07
    assert pos["sl"] == 1.07173
    assert pos["tp"] == 1.06655
    assert pos["risk_usd"] == 0.1903
    assert res["plan"]["executed_mode"] == "live"
    assert res["plan"]["ticket"] == "L-100001"
    assert res["account"]["mode"] == "live"
    assert res["account"]["balance"] == 20.0
    assert res["account"]["live"]["balance"] == 20.0
    assert len(res["account"]["open_positions"]) == 1

    headers = {"X-Sillage-Token": sim_bridge["token"]}
    with httpx.Client(base_url=sim_bridge["url"], trust_env=False, timeout=5) as http:
        positions = http.get("/positions?symbol=EURUSDm", headers=headers).json()["positions"]
        assert len(positions) == 1
        assert positions[0]["symbol"] == "EURUSDm"  # casse préservée
        assert positions[0]["ticket"] == 100001
        other_case = http.get("/positions?symbol=EURUSDM", headers=headers).json()["positions"]
        assert other_case == []

    # Une deuxième position est refusée par le risk gate (une seule à la fois).
    second = new_demo_plan()
    with pytest.raises(execution.ExecutionError) as second_exc:
        execution.execute_plan(second["id"], confirm=True, phrase="EXECUTER", now=NOW)
    assert second_exc.value.status_code == 409
    assert "Une seule position" in second_exc.value.message
    assert "one_position" in fail_keys(second_exc.value.details["checks"])

    account = execution.account_view(now=NOW)
    assert account["mode"] == "live"
    assert account["balance"] == 20.0
    assert account["live"]["balance"] == 20.0
    assert len(account["open_positions"]) == 1

    closed = execution.close_position("L-100001", now=NOW)
    assert closed["ok"] is True
    assert closed["mode"] == "live"
    assert "clôturée" in closed["message"]
    trade = closed["trade"]
    assert trade["ticket"] == "L-100001"
    assert trade["mt5_ticket"] == 100001
    assert trade["mode"] == "live"
    assert trade["symbol"] == "EURUSDm"
    assert trade["exit"] == 1.07012
    assert trade["pnl_usd"] == -0.0132
    assert trade["r_multiple"] == -0.069
    assert trade["reason"] == "manual"
    assert closed["account"]["mode"] == "live"
    assert closed["account"]["balance"] == 19.9868
    assert closed["account"]["live"]["balance"] == 19.9868
    assert closed["account"]["open_positions"] == []
    assert sim_bridge["broker"].balance == 19.9868
    assert sim_bridge["broker"].positions("EURUSDm") == []

    journal = execution.journal()
    assert journal["stats"]["total_trades"] == 1
    assert journal["stats"]["net_pnl_usd"] == -0.0132
    assert journal["trades"][0]["ticket"] == "L-100001"
    assert journal["trades"][0]["mode"] == "live"
    assert journal["open_positions"] == []

    # Réinitialiser la simulation papier ne touche pas au journal réel.
    execution.reset_paper(now=NOW)
    journal = execution.journal()
    assert journal["stats"]["total_trades"] == 1
    assert journal["trades"][0]["ticket"] == "L-100001"

    # Le solde réel reste relu depuis le pont en mode live.
    live_account = execution.account_view(now=NOW)
    assert live_account["mode"] == "live"
    assert live_account["balance"] == 19.9868

    # Retour en papier : solde simulé intact (20 $) et solde réel conservé.
    execution.update_execution_settings({"mode": "paper"})
    paper_account = execution.account_view(now=NOW)
    assert paper_account["mode"] == "paper"
    assert paper_account["balance"] == 20.0
    assert paper_account["live"]["balance"] == 19.9868
    assert paper_account["live"]["trades_count"] == 1

    execution.update_execution_settings({"mode": "live"})
    back_live = execution.account_view(now=NOW)
    assert back_live["mode"] == "live"
    assert back_live["balance"] == 19.9868


def test_live_bridge_unreachable(demo_analysis):
    execution.update_execution_settings({
        "mode": "live", "bridge_url": "http://127.0.0.1:9", "bridge_token": "x",
    })
    plan = demo_analysis["plan"]

    test = execution.test_bridge()
    assert test["ok"] is False
    assert test["reachable"] is False
    assert "injoignable" in test["message"].lower()

    with pytest.raises(execution.ExecutionError) as exc:
        execution.execute_plan(plan["id"], confirm=True, phrase="EXECUTER", now=NOW)
    assert exc.value.status_code == 503
    assert "injoignable" in exc.value.message.lower()
    assert storage.load_state()["live"]["positions"] == []


def test_settings_helpers_validate_and_hide_token():
    defaults = execution.get_execution_settings()
    assert set(defaults) == {
        "mode", "bridge_url", "symbol", "token_set", "confirm_phrase",
        "modes", "paper_starting_balance",
    }
    assert defaults["paper_starting_balance"] == 20.0

    with pytest.raises(execution.ExecutionError) as exc:
        execution.update_execution_settings({"mode": "scalping"})
    assert exc.value.status_code == 422

    for url in ("http://example.com:8787", "ftp://127.0.0.1:8787", "http://10.0.0.2:8787"):
        with pytest.raises(execution.ExecutionError) as exc:
            execution.update_execution_settings({"bridge_url": url})
        assert exc.value.status_code == 422

    with pytest.raises(execution.ExecutionError):
        execution.update_execution_settings({"bridge_token": "x" * 257})
    with pytest.raises(execution.ExecutionError):
        execution.update_execution_settings({"bridge_token": "bad\nchar"})
    with pytest.raises(execution.ExecutionError):
        execution.update_execution_settings({"symbol": "no spaces"})

    saved = execution.update_execution_settings({
        "mode": "live", "bridge_url": "http://127.0.0.1:8787/",
        "bridge_token": "abc123", "symbol": "EURUSDm",
    })
    assert saved["mode"] == "live"
    assert saved["bridge_url"] == "http://127.0.0.1:8787"
    assert saved["token_set"] is True
    assert "bridge_token" not in saved
    assert saved["symbol"] == "EURUSDm"

    lowered = execution.update_execution_settings({"symbol": "eurusdm"})
    assert lowered["symbol"] == "eurusdm"
    cleared = execution.update_execution_settings({"clear_bridge_token": True})
    assert cleared["token_set"] is False


# ---------------------------------------------------------------------------
# Parcours HTTP complets
# ---------------------------------------------------------------------------

def test_api_paper_roundtrip(client, demo_analysis):
    plan = demo_analysis["plan"]
    res = client.post("/api/execute", json={"plan_id": plan["id"]})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["ok"] is True
    assert data["mode"] == "paper"
    assert data["ticket"] == "P-000001"
    assert len(data["checks"]) == 13
    assert data["account"]["balance"] == 20.0
    assert len(data["account"]["open_positions"]) == 1

    duplicate = client.post("/api/execute", json={"plan_id": plan["id"]})
    assert duplicate.status_code == 409
    assert duplicate.json()["ok"] is False
    assert "déjà exécuté" in duplicate.json()["detail"].lower()

    account = client.get("/api/account").json()
    assert account["balance"] == 20.0
    assert len(account["open_positions"]) == 1
    assert "session" in account

    journal = client.get("/api/journal").json()
    assert journal["stats"]["total_trades"] == 0
    assert len(journal["open_positions"]) == 1
    assert journal["open_positions"][0]["ticket"] == "P-000001"
    assert journal["open_positions"][0]["floating_usd"] == -0.0231
    assert len(journal["analyses"]) == 1

    closed = client.post("/api/positions/P-000001/close")
    assert closed.status_code == 200
    cbody = closed.json()
    assert cbody["ok"] is True
    assert cbody["trade"]["ticket"] == "P-000001"
    assert cbody["trade"]["exit"] == 1.07021
    assert cbody["trade"]["pnl_usd"] == -0.0231
    assert cbody["account"]["balance"] == 19.9769
    assert cbody["account"]["open_positions"] == []

    account = client.get("/api/account").json()
    assert account["balance"] == 19.9769
    assert account["open_positions"] == []

    journal = client.get("/api/journal").json()
    assert journal["stats"]["total_trades"] == 1
    assert journal["stats"]["net_pnl_usd"] == -0.0231
    assert journal["equity"][-1]["balance"] == 19.9769

    reset = client.post("/api/account/reset")
    assert reset.status_code == 200
    assert reset.json()["account"]["balance"] == 20.0
    journal = client.get("/api/journal").json()
    assert journal["trades"] == []
    assert len(journal["analyses"]) == 1
    assert any(e["kind"] == "reset" for e in journal["events"])


def test_api_live_roundtrip(client, sim_bridge, demo_analysis, monkeypatch):
    monkeypatch.setattr(execution, "_utc_now", lambda: NOW)
    plan = demo_analysis["plan"]

    saved = client.put("/api/execution/settings", json={
        "mode": "live", "bridge_url": sim_bridge["url"],
        "bridge_token": sim_bridge["token"], "symbol": "EURUSDm",
    })
    assert saved.status_code == 200

    test = client.post("/api/execution/test").json()
    assert test["ok"] is True
    assert test["account"]["balance"] == 20.0

    no_confirm = client.post("/api/execute", json={"plan_id": plan["id"]})
    assert no_confirm.status_code == 428
    assert no_confirm.json()["ok"] is False

    wrong = client.post("/api/execute", json={
        "plan_id": plan["id"], "confirm": True, "phrase": "oui",
    })
    assert wrong.status_code == 428

    sent = client.post("/api/execute", json={
        "plan_id": plan["id"], "confirm": True, "phrase": "EXECUTER",
    })
    assert sent.status_code == 200, sent.text
    body = sent.json()
    assert body["ok"] is True
    assert body["mode"] == "live"
    assert body["ticket"] == "L-100001"
    assert body["account"]["mode"] == "live"
    assert body["account"]["balance"] == 20.0
    assert len(body["account"]["open_positions"]) == 1

    account = client.get("/api/account").json()
    assert account["mode"] == "live"
    assert account["balance"] == 20.0
    assert len(account["open_positions"]) == 1

    closed = client.post("/api/positions/L-100001/close")
    assert closed.status_code == 200
    cbody = closed.json()
    assert cbody["ok"] is True
    assert cbody["trade"]["pnl_usd"] == -0.0132
    assert cbody["account"]["balance"] == 19.9868
    assert cbody["account"]["open_positions"] == []

    journal = client.get("/api/journal").json()
    assert journal["stats"]["total_trades"] == 1
    assert journal["trades"][0]["ticket"] == "L-100001"
    assert journal["stats"]["net_pnl_usd"] == -0.0132

    account = client.get("/api/account").json()
    assert account["balance"] == 19.9868
