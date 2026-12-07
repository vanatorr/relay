"""v0: "I didn't catch that" is only spoken for a real attempt to talk, never for a stray take."""
import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
relay = pytest.importorskip("relay")


@pytest.fixture
def said(monkeypatch):
    out = []
    monkeypatch.setattr(relay.speaker, "say", lambda text, **kw: out.append(text))
    monkeypatch.setattr(relay, "log", lambda *a: None)
    return out


@pytest.mark.parametrize("take", [
    (0.8, 0.011, 2.0),   # quick re-press right after a message was sent
    (3.0, 0.4, 2.0),     # real level, but started 2 s after the previous take
    (0.6, 0.3, 60.0),    # a tap
    (2.2, 0.0, 60.0),    # silence
])
def test_stray_take_is_not_answered(said, take):
    relay.handle_talk("", take)
    assert said == []


def test_real_attempt_still_answered(said):
    relay.handle_talk("", (3.0, 0.3, 60.0))
    assert said == ["I didn't catch that."]


def test_recorder_measures_gap(monkeypatch):
    import numpy as np
    r = relay.Recorder()
    monkeypatch.setattr(relay, "earcon", lambda *a: None)
    monkeypatch.setattr(relay, "log", lambda *a: None)
    monkeypatch.setattr(relay.time, "sleep", lambda s: None)

    class Dev:
        def close(self):
            pass
    t = [1000.0]
    monkeypatch.setattr(relay.time, "time", lambda: t[0])
    for start, samples in ((990.0, 16000 * 5), (998.0, 16000)):
        r.active, r.dev, r.mode, r.started = True, Dev(), "talk", start
        r.chunks = [(np.full(samples, 300, dtype=np.int16)).tobytes()]
        t[0] = start + samples / 16000
        r.stop()
    secs, peak, gap = r.take
    assert secs == pytest.approx(1.0) and gap == pytest.approx(3.0)
    assert not relay.worth_saying_missed(r.take)
