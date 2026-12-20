"""The real play_sentences with a fake sound device and a fake voice: streamed sentences are taken by the
line already playing, progress is exact, and a stop closes at once. No audio device is opened."""
import io
import os
import sys
import threading
import time
import wave

import numpy as np
import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
relay = pytest.importorskip("relay")
from fakes_v0 import wait_until  # noqa: E402


def wav_bytes(seconds=0.4, sr=16000):
    pcm = (np.sin(2 * np.pi * 440 * np.arange(int(seconds * sr)) / sr) * 8000).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class FakeDevice:
    """Pulls audio from the generator the way miniaudio does, as fast as 'real time' allows."""

    instances = []

    def __init__(self, **kw):
        self.backend, self.device_name, self.closed = "fake", "fake", False
        self.pulled = 0
        FakeDevice.instances.append(self)

    def start(self, gen):
        def run():
            req = 160  # frames per callback: 10 ms at 16 kHz
            try:
                while not self.closed:
                    chunk = gen.send(req)
                    self.pulled += len(chunk)
                    time.sleep(0.01)
            except StopIteration:
                pass

        self.t = threading.Thread(target=run, daemon=True)
        self.t.start()

    def close(self):
        self.closed = True


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(relay, "FAKE_AUDIO", False)  # exercise the real player...
    monkeypatch.setattr(relay, "log", lambda *a: None)
    FakeDevice.instances.clear()
    monkeypatch.setattr(relay.miniaudio, "PlaybackDevice", FakeDevice)  # ...but on a fake device
    monkeypatch.setattr(relay, "synth", lambda text: wav_bytes(0.25))  # ...and a fake voice
    monkeypatch.setitem(relay.CFG, "sentence_pause_ms", 40)
    monkeypatch.setitem(relay.CFG, "paragraph_pause_ms", 80)
    monkeypatch.setitem(relay.CFG, "volume", 1.0)


def test_plays_all_sentences_and_reports_progress(rig):
    prog = {}
    stop = threading.Event()
    relay.play_sentences("This is the first sentence. This is the second sentence.", stop, prog)
    assert len(prog["sents"]) == 2 and len(prog["ends"]) == 2
    assert prog["consumed"] >= prog["ends"][0]  # the first sentence was played to its end at least
    assert FakeDevice.instances[0].closed


def test_streamed_sentences_join_the_line_that_is_playing(rig):
    pending = ["The third sentence came late.", "And a fourth one after it."]
    calls = []

    def more():
        calls.append(time.time())
        return pending.pop(0) if pending else None

    prog = {"more": more}
    stop = threading.Event()
    relay.play_sentences("This is the first sentence. This is the second sentence.", stop, prog)
    assert " ".join(prog["sents"]).endswith("And a fourth one after it.")
    assert len(prog["ends"]) == len(prog["sents"]) == 4
    assert len(FakeDevice.instances) == 1  # one device for the whole answer, no gap per sentence
    gaps = np.diff([0] + prog["ends"])
    assert all(g > 0 for g in gaps)


def test_stop_closes_the_device_at_once_and_tells_what_was_heard(rig):
    prog = {"more": lambda: None}
    stop = threading.Event()
    t = threading.Thread(target=relay.play_sentences, args=("One sentence here. Two sentences here. Three sentences here.", stop, prog))
    t0 = time.time()
    t.start()
    assert wait_until(lambda: FakeDevice.instances and FakeDevice.instances[0].pulled > 4000)
    stop.set()
    t.join(2)
    assert not t.is_alive() and FakeDevice.instances[0].closed
    assert time.time() - t0 < 1.5
    assert prog["consumed"] < prog["ends"][-1]


def test_the_speaker_hands_streamed_lines_to_the_playing_one(rig, monkeypatch):
    monkeypatch.setattr(relay, "maybe_auto_switch", lambda *a, **k: None)
    sp = relay.Speaker()
    sp.stream_open("brain")
    sp.say("Payments fix is done and the tests pass.", tag="brain")
    assert wait_until(lambda: sp.speaking.is_set())
    time.sleep(0.1)
    sp.say("It is waiting on your approval to push.", tag="brain")
    sp.say("Passed on.", keep=False)  # another source: spoken after, never merged
    sp.stream_close("brain")
    assert wait_until(lambda: not sp.speaking.is_set() and sp.q.empty(), timeout=5)
    assert len(FakeDevice.instances) == 2  # the answer on one device, the acknowledgement on another
