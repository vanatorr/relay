"""RELAY_CONFIG / RELAY_PORT / RELAY_LOG let a second test instance run beside the live Relay, and a
partial nested setting in config.json keeps the other defaults."""
import json
import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
relay = pytest.importorskip("relay")


def test_tests_never_use_the_live_port_or_log():
    assert relay.CFG["port"] != 47811
    assert os.path.abspath(relay.LOG) != os.path.join(ROOT, "relay.log")


def test_config_and_port_overrides(monkeypatch, tmp_path):
    mine = tmp_path / "other.json"
    mine.write_text(json.dumps({"volume": 0.25, "hotkeys": {"talk": "f7"}}), encoding="utf-8")
    monkeypatch.setenv("RELAY_CONFIG", str(mine))
    monkeypatch.setenv("RELAY_PORT", "47777")
    cfg = relay.load_config()
    assert cfg["port"] == 47777 and cfg["volume"] == 0.25
    assert cfg["hotkeys"]["talk"] == "f7" and cfg["hotkeys"]["stop"]  # defaults of the other keys stay


def test_partial_nested_setting_keeps_defaults(monkeypatch, tmp_path):
    mine = tmp_path / "other.json"
    mine.write_text(json.dumps({"voice_mode": {"enabled": True}}), encoding="utf-8")
    monkeypatch.setenv("RELAY_CONFIG", str(mine))
    cfg = relay.load_config()
    assert cfg["voice_mode"]["enabled"] is True
    assert cfg["voice_mode"]["end_silence_ms"] == 800  # not wiped by the shallow update
