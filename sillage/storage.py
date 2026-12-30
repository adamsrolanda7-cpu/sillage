"""Persistance locale SILLAGE (état JSON, plans, captures, réglages).

Tout reste sur la machine, dans ~/.local/share/sillage par défaut.
Les fichiers d'état sont créés avec des permissions restrictives (0600).
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()


def data_dir() -> Path:
    base = Path(os.environ.get("SILLAGE_DATA_DIR", str(Path.home() / ".local" / "share" / "sillage")))
    base.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(base, 0o700)
    except OSError:
        pass
    return base


def charts_dir() -> Path:
    path = data_dir() / "charts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def state_path() -> Path:
    return data_dir() / "state.json"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_state() -> dict[str, Any]:
    return {
        "version": 1,
        "created_at": now_iso(),
        "paper": {
            "starting_balance": 20.0,
            "balance": 20.0,
            "positions": [],
            "trades": [],
            "next_ticket": 1,
        },
        "live": {
            "positions": [],
            "trades": [],
            "next_ticket": 1,
        },
        "plans": {},
        "analyses": [],
        "events": [],
        "execution": {
            "mode": "paper",
            "bridge_url": "http://127.0.0.1:8787",
            "bridge_token": "",
            "symbol": "EURUSDm",
        },
    }


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        try:
            os.chmod(tmp_name, 0o600)
        except OSError:
            pass
        os.replace(tmp_name, path)
    finally:
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass


def load_state() -> dict[str, Any]:
    with _LOCK:
        path = state_path()
        if not path.exists():
            state = default_state()
            _write_json(path, state)
            return state
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            # État corrompu : on sauvegarde l'ancien et on repart proprement
            try:
                path.replace(path.with_suffix(f".corrupt.{int(time.time())}.json"))
            except OSError:
                pass
            data = default_state()
            _write_json(path, data)
        # Migration douce des clés manquantes
        defaults = default_state()
        for key, val in defaults.items():
            data.setdefault(key, val)
        for key in ("paper", "live", "execution"):
            for k, v in defaults[key].items():
                data[key].setdefault(k, v)
        return data


def save_state(state: dict[str, Any]) -> None:
    with _LOCK:
        _write_json(state_path(), state)


def mutate_state(fn):
    """Exécute fn(state) sous verrou et sauvegarde."""
    with _LOCK:
        state = load_state()
        result = fn(state)
        save_state(state)
        return result


# --- plans -----------------------------------------------------------------

def store_plan(plan: dict[str, Any]) -> None:
    def _mut(state: dict[str, Any]) -> None:
        plans = state.setdefault("plans", {})
        plans[plan["id"]] = plan
        # Ne conserver que les 60 derniers plans
        if len(plans) > 60:
            ordered = sorted(plans.items(), key=lambda kv: kv[1].get("created_at", ""))
            for key, _ in ordered[:-60]:
                plans.pop(key, None)
    mutate_state(_mut)


def get_plan(plan_id: str) -> dict[str, Any] | None:
    state = load_state()
    return state.get("plans", {}).get(plan_id)


def add_analysis_summary(summary: dict[str, Any]) -> None:
    def _mut(state: dict[str, Any]) -> None:
        items = state.setdefault("analyses", [])
        items.append(summary)
        state["analyses"] = items[-80:]
    mutate_state(_mut)


def add_event(kind: str, payload: dict[str, Any], message: str = "") -> None:
    def _mut(state: dict[str, Any]) -> None:
        events = state.setdefault("events", [])
        events.append({"time": now_iso(), "kind": kind, "message": message, "payload": payload})
        state["events"] = events[-300:]
    mutate_state(_mut)


# --- captures --------------------------------------------------------------

def save_chart(image_bytes: bytes, ext: str = "png") -> str:
    safe_ext = ext.lower().lstrip(".") if ext.lower().lstrip(".") in {"png", "jpg", "jpeg", "webp"} else "png"
    name = f"chart_{int(time.time() * 1000)}_{os.urandom(3).hex()}.{safe_ext}"
    path = charts_dir() / name
    path.write_bytes(image_bytes)
    # Purger les captures les plus anciennes
    files = sorted(charts_dir().glob("chart_*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[50:]:
        try:
            old.unlink()
        except OSError:
            pass
    return name


def chart_path(name: str) -> Path | None:
    # Empêche toute traversée de répertoire
    if not name or "/" in name or "\\" in name or ".." in name:
        return None
    candidate = (charts_dir() / name).resolve()
    try:
        candidate.relative_to(charts_dir().resolve())
    except ValueError:
        return None
    if candidate.is_file() and candidate.name.startswith("chart_"):
        return candidate
    return None
