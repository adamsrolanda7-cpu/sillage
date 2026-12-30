"""Tests de la CLI de lancement (port par défaut, accès réseau local)."""
from __future__ import annotations

import sys

import pytest

from sillage import __main__ as cli


def test_defaults_loopback_and_port_8080():
    args = cli.build_parser().parse_args([])
    assert args.host == "127.0.0.1"
    assert args.port == 8080
    assert args.lan is False
    assert args.allow_remote is False
    assert args.no_browser is False


def test_lan_binds_all_interfaces_and_allows_remote():
    args = cli.build_parser().parse_args(["--lan"])
    cli.apply_lan(args)
    assert args.host == "0.0.0.0"
    assert args.allow_remote is True


def test_lan_keeps_explicit_non_loopback_host():
    args = cli.build_parser().parse_args(["--lan", "--host", "192.168.1.50", "--port", "8090"])
    cli.apply_lan(args)
    assert args.host == "192.168.1.50"
    assert args.port == 8090
    assert args.allow_remote is True


def test_refuses_remote_without_flag(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["sillage", "--host", "0.0.0.0"])
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 2


def test_help_mentions_lan_and_default_port(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.build_parser().parse_args(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "--lan" in out
    assert "8080" in out


def test_lan_addresses_are_ipv4_non_loopback():
    ips = cli.lan_addresses()
    assert isinstance(ips, list)
    assert len(ips) == len(set(ips))
    for ip in ips:
        assert ":" not in ip
        assert not ip.startswith("127.")
