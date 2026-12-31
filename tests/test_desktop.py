"""Tests de l'installation sur le bureau (raccourci .desktop, lanceur, arrêt)."""
from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "script",
    [
        "run.sh",
        "setup-env.sh",
        "install-desktop.sh",
        "desktop/sillage-launch.sh",
        "desktop/sillage-stop.sh",
    ],
)
def test_shell_scripts_have_valid_syntax(script: str):
    result = subprocess.run(
        ["bash", "-n", str(REPO_ROOT / script)],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_install_and_uninstall_desktop_shortcut(tmp_path: Path):
    home = tmp_path / "maison test"
    desktop = home / "Bureau"
    home.mkdir()
    data_home = home / ".local" / "share"
    state_dir = data_home / "sillage"
    env = os.environ.copy()
    env.update(
        {
            "HOME": str(home),
            "XDG_DATA_HOME": str(data_home),
            "SILLAGE_DESKTOP_DIR": str(desktop),
            "SILLAGE_DATA_DIR": str(state_dir),
        }
    )

    install = subprocess.run(
        ["bash", str(REPO_ROOT / "install-desktop.sh"), "--no-deps"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert install.returncode == 0, install.stdout + install.stderr

    app_dir = data_home / "sillage-app"
    icon = data_home / "icons" / "hicolor" / "scalable" / "apps" / "sillage.svg"
    desktop_file = desktop / "SILLAGE.desktop"
    menu_file = data_home / "applications" / "sillage.desktop"
    stop_file = data_home / "applications" / "sillage-stop.desktop"

    assert app_dir.is_dir()
    assert (app_dir / "sillage" / "app.py").is_file()
    assert (app_dir / "setup-env.sh").is_file()
    assert (app_dir / "desktop" / "sillage-launch.sh").is_file()
    assert not (app_dir / ".git").exists()
    assert not (app_dir / ".venv").exists()
    assert os.access(app_dir / "desktop" / "sillage-launch.sh", os.X_OK)

    assert icon.is_file()
    assert desktop_file.is_file()
    assert menu_file.is_file()
    assert stop_file.is_file()
    assert os.access(desktop_file, os.X_OK)

    content = desktop_file.read_text(encoding="utf-8")
    assert "[Desktop Entry]" in content
    assert "Type=Application" in content
    assert "Name=SILLAGE — Trading Desk" in content
    assert f'Exec="{app_dir}/desktop/sillage-launch.sh"' in content
    assert f"Icon={icon}" in content
    assert "Terminal=false" in content
    assert menu_file.read_text(encoding="utf-8") == content
    stop_content = stop_file.read_text(encoding="utf-8")
    assert f'Exec="{app_dir}/desktop/sillage-stop.sh"' in stop_content
    assert "Name=SILLAGE — Arrêter" in stop_content

    # L'état utilisateur doit survivre à la désinstallation.
    state_dir.mkdir(parents=True, exist_ok=True)
    (state_dir / "state.json").write_text("{}", encoding="utf-8")

    uninstall = subprocess.run(
        ["bash", str(REPO_ROOT / "install-desktop.sh"), "--uninstall"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert uninstall.returncode == 0, uninstall.stdout + uninstall.stderr
    assert not desktop_file.exists()
    assert not menu_file.exists()
    assert not stop_file.exists()
    assert not icon.exists()
    assert not app_dir.exists()
    assert (state_dir / "state.json").is_file()


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 (API BaseHTTPRequestHandler)
        if self.path == "/api/health":
            body = json.dumps(
                {"ok": True, "name": "SILLAGE", "version": "1.0.0", "status": "ready"}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):  # silence
        return


def test_launcher_opens_browser_when_sillage_already_running(tmp_path: Path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), _HealthHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    opened_log = tmp_path / "opened.txt"
    fake_xdg = fake_bin / "xdg-open"
    fake_xdg.write_text(
        "#!/usr/bin/env bash\nprintf '%s\\n' \"$1\" > \"$XDG_OPEN_LOG\"\n",
        encoding="utf-8",
    )
    fake_xdg.chmod(0o755)

    env = os.environ.copy()
    env.update(
        {
            "HOME": str(tmp_path),
            "PATH": f"{fake_bin}:{env.get('PATH', '')}",
            "SILLAGE_DATA_DIR": str(tmp_path / "data"),
            "SILLAGE_DESKTOP_PORT": str(port),
            "XDG_OPEN_LOG": str(opened_log),
        }
    )
    try:
        result = subprocess.run(
            ["bash", str(REPO_ROOT / "desktop" / "sillage-launch.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )
    finally:
        server.shutdown()
        server.server_close()

    assert result.returncode == 0, result.stdout + result.stderr
    assert opened_log.read_text(encoding="utf-8").strip() == f"http://127.0.0.1:{port}/"


def test_stop_script_refuses_to_kill_unrelated_process(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    sleeper = subprocess.Popen(["sleep", "30"])
    try:
        (data_dir / "server.pid").write_text(str(sleeper.pid), encoding="utf-8")
        env = os.environ.copy()
        env["SILLAGE_DATA_DIR"] = str(data_dir)
        result = subprocess.run(
            ["bash", str(REPO_ROOT / "desktop" / "sillage-stop.sh")],
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )
        assert result.returncode == 1
        assert sleeper.poll() is None
    finally:
        sleeper.kill()
        sleeper.wait(timeout=5)


def test_stop_script_without_pid_file_is_inert(tmp_path: Path):
    env = os.environ.copy()
    env["SILLAGE_DATA_DIR"] = str(tmp_path / "vide")
    result = subprocess.run(
        ["bash", str(REPO_ROOT / "desktop" / "sillage-stop.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0
