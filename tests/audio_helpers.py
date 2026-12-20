"""WAV fixtures and synthetic noise for the voice-mode tests. All 16 kHz mono float32."""
import os
import time
import wave

import numpy as np

RATE = 16000
FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def load_wav(name):
    with wave.open(os.path.join(FIX, name + ".wav")) as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1
        return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0


def silence(sec):
    return np.zeros(int(sec * RATE), dtype=np.float32)


def noise(sec, level=0.005, seed=0):
    return np.random.default_rng(seed).normal(0, level, int(sec * RATE)).astype(np.float32)


def hum(sec, level=0.05):
    t = np.arange(int(sec * RATE)) / RATE
    return (level * (np.sin(2 * np.pi * 50 * t) + 0.5 * np.sin(2 * np.pi * 150 * t))).astype(np.float32)


def energy_onset(x, thresh=0.02):
    """Index of the first sample that is clearly sound: the speech onset, found without any VAD."""
    return int(np.argmax(np.abs(x) > thresh))


def to_int16(x):
    return (np.clip(x, -1, 1) * 32767).astype(np.int16)


def delayed(x, sec):
    return np.concatenate([np.zeros(int(sec * RATE), dtype=np.float32), x])[:len(x)]


def feed_stream(vm, x, realtime=False, chunk_ms=32):
    """Feed audio to a VoiceMode in capture-sized chunks. realtime=True paces it like a live mic and
    returns the wall time that sample 0 was 'captured' (the chunk for sample i is fed at t0 + i/16000).
    Otherwise it goes in as fast as the VAD runs. Returns (t0, events)."""
    n = int(RATE * chunk_ms / 1000)
    events = []
    t0 = time.time()
    for i in range(0, len(x), n):
        chunk = x[i:i + n]
        if realtime:
            wait = t0 + (i + len(chunk)) / RATE - time.time()
            if wait > 0:
                time.sleep(wait)
        events += vm.feed(to_int16(chunk), time.time() if realtime else t0 + (i + len(chunk)) / RATE)
    return t0, events
