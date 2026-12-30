"""Fixtures partagées des tests SILLAGE.

Chaque test reçoit un dossier de données isolé et un service de marché hors
ligne : aucun réseau, aucun état réel partagé entre les tests.
"""
from __future__ import annotations

import importlib.util
import sys
import threading
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sillage import market_data  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_sillage(tmp_path, monkeypatch):
    """Isole le stockage local et force les données embarquées pour chaque test."""
    monkeypatch.setenv("SILLAGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("SILLAGE_OFFLINE", "1")
    market_data._market_service = None
    yield
    market_data._market_service = None


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from sillage.app import app

    return TestClient(app)


@pytest.fixture
def demo_analysis():
    """Analyse de démonstration complète (OCR mis en cache entre les tests)."""
    from sillage import analysis
    from sillage.market_data import MarketDataService

    return analysis.analyze_demo(market_service=MarketDataService(offline=True))


def _load_bridge_module():
    name = "sillage_mt5_bridge"
    if name in sys.modules:
        return sys.modules[name]
    path = ROOT / "bridge" / "mt5_bridge.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="session")
def bridge_module():
    return _load_bridge_module()


@pytest.fixture
def sim_bridge(bridge_module):
    """Pont MT5 simulé sur un port libre, avec jeton de test."""
    broker = bridge_module.SimBroker("EURUSDm", balance=20.0, price=1.07)
    token = "test-token"
    server = bridge_module.make_server("127.0.0.1", 0, broker, token, "simulate")
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    info: dict[str, Any] = {"url": url, "token": token, "broker": broker, "server": server}
    try:
        yield info
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
