"""A test instance of Relay can never reach the owner's speakers, microphone, desktop, Claude chats or
Claude processes, and a second copy cannot share the live port."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
relay = pytest.importorskip("relay")
INSTANCE_CFG = os.path.join(ROOT, "tests", "fixtures", "relay_instance_config.json")


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_the_test_run_itself_is_a_guarded_instance():
    assert relay.TEST_INSTANCE and relay.FAKE_AUDIO
    assert relay.CLAUDE_DIR != os.path.join(os.path.expanduser("~"), ".claude")
    assert not os.path.isdir(relay.SESSIONS_DIR) or not os.listdir(relay.SESSIONS_DIR)
    assert relay.CFG["port"] != 47811


def test_no_sound_no_typing_no_chat_switching_no_mic(monkeypatch):
    called = []
    monkeypatch.setattr(relay.winsound, "Beep", lambda *a: called.append("beep"))
    monkeypatch.setattr(relay.winsound, "PlaySound", lambda *a: called.append("playsound"))
    monkeypatch.setattr(relay.winsound, "MessageBeep", lambda *a: called.append("messagebeep"))
    monkeypatch.setattr(relay.miniaudio, "PlaybackDevice", lambda *a, **k: called.append("playback device"))
    monkeypatch.setattr(relay.miniaudio, "CaptureDevice", lambda *a, **k: called.append("capture device"))
    monkeypatch.setattr(relay.os, "startfile", lambda *a: called.append("startfile"))
    monkeypatch.setattr(relay.user32, "keybd_event", lambda *a: called.append("keys"))
    monkeypatch.setattr(relay, "log", lambda *a: None)
    relay.earcon("tick")
    relay.earcon("start")
    relay.chime()
    relay.beep(900, 50)
    relay.paste_text("hello", press_enter=True)
    relay.deliver({"host": "h1", "name": "x", "id": "a"}, "hello")
    relay.maybe_auto_switch("h1")
    relay.recorder.start("talk")
    stop = relay.threading.Event()
    relay.play_sentences("This is spoken. And this is too.", stop)
    assert called == []
    assert relay.recorder.active is False


def test_the_fake_sink_keeps_barge_in_working(monkeypatch):
    logs = []
    monkeypatch.setattr(relay, "log", lambda *a: logs.append(" ".join(map(str, a))))
    stop = relay.threading.Event()
    prog = {}
    relay.play_sentences("First one. Second one. Third one.", stop, prog)
    assert " ".join(prog["sents"]) == "First one. Second one. Third one."
    assert prog["consumed"] == prog["ends"][-1]
    assert any("fake audio:" in l for l in logs)


def test_a_test_instance_never_starts_a_claude_process(monkeypatch):
    """subprocess.Popen is replaced by a recorder for the whole test, so even a broken guard cannot launch
    anything real."""
    launched = []

    def recorder(*a, **k):
        launched.append(a)
        raise OSError("blocked by the test")

    monkeypatch.setattr(relay.subprocess, "Popen", recorder)
    b = relay.Brain(popen=recorder, which=lambda name: "claude.exe")
    assert b.popen is relay.subprocess.Popen  # the case the guard is about: the default launcher
    assert b._spawn() is None
    assert launched == []  # refused before it ever tried to start a process


def test_a_second_hub_cannot_bind_a_port_already_served():
    port = free_port()
    first = relay.Hub(("127.0.0.1", port), relay.Handler)
    try:
        with pytest.raises(OSError):
            relay.Hub(("127.0.0.1", port), relay.Handler)
    finally:
        first.server_close()


def test_a_real_second_instance_boots_silently_on_its_own_port_and_log(tmp_path):
    port = free_port()
    log = tmp_path / "instance.log"
    env = {**os.environ, "RELAY_PORT": str(port), "RELAY_CONFIG": INSTANCE_CFG, "RELAY_LOG": str(log),
           "RELAY_CLAUDE_DIR": str(tmp_path / "claude")}
    env.pop("RELAY_REAL_AUDIO", None)
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "relay.py"), "--quiet"], env=env, cwd=str(tmp_path),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
    try:
        import urllib.request
        end = time.time() + 20
        up = False
        while time.time() < end and not up:
            try:
                state = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=1).read())
                up = True
            except Exception:
                time.sleep(0.2)
        assert up, log.read_text(encoding="utf-8") if log.exists() else "no log"
        assert state["sessions"] == [] and state["muted"] is False  # an empty sessions folder, not the owner's
        req = urllib.request.Request(f"http://127.0.0.1:{port}/say", data=json.dumps({"text": "Hello from the test."}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=2).read()
        end = time.time() + 5
        text = ""
        while time.time() < end and "fake audio:" not in text:
            time.sleep(0.2)
            text = log.read_text(encoding="utf-8") if log.exists() else ""
        assert "TEST INSTANCE" in text and "fake audio: Hello from the test." in text
        assert "playing on" not in text and "synth " not in text  # nothing reached a sound device
    finally:
        proc.kill()  # only the one this test started, by its own handle
        proc.wait(10)
