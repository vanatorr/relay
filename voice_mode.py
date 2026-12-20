"""Hands-free voice mode for Relay v0: VAD-gated listening that can interrupt Relay while it speaks.

Nothing here imports relay.py: relay.py hands in the callbacks (is Relay speaking, cut it, handle an
utterance), so every part can be tested with WAV files and no sound device.

Pipeline: mic frames (32 ms, 16 kHz) -> Silero VAD probability -> Segmenter -> events:
  speech_start  speech was sustained long enough to be you (not a click)
  barge         you kept talking for barge_min_ms while Relay was speaking: cut it now
  utterance     speech followed by end_silence_ms of silence: the audio to transcribe
  blip          a sound too short to be an utterance (dropped)
Whisper only ever sees the "utterance" segments.
"""
from __future__ import annotations

import collections
import os
import queue
import threading
import time
from dataclasses import dataclass
from typing import Callable, NamedTuple, Optional

import numpy as np

RATE = 16000
FRAME = 512  # 32 ms at 16 kHz: the frame Silero expects
FRAME_MS = FRAME * 1000.0 / RATE


# --------------------------------------------------------------------------- VAD
def vad_model_path():
    """Silero VAD v6, shipped inside faster-whisper (already installed for speech recognition)."""
    from faster_whisper.utils import get_assets_path

    return os.path.join(get_assets_path(), "silero_vad_v6.onnx")


class StreamingVad:
    """One-frame-at-a-time Silero VAD. The LSTM state and the 64-sample context carry across frames, so
    one instance serves one audio stream and must be reset() between sessions."""

    CONTEXT = 64

    def __init__(self, path=None):
        import onnxruntime

        opts = onnxruntime.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.log_severity_level = 4
        self._sess = onnxruntime.InferenceSession(path or vad_model_path(), providers=["CPUExecutionProvider"],
                                                  sess_options=opts)
        self.reset()

    def reset(self):
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._ctx = np.zeros((1, self.CONTEXT), dtype=np.float32)

    def prob(self, frame):
        """Speech probability (0 to 1) of one 512-sample float32 frame."""
        frame = np.asarray(frame, dtype=np.float32).reshape(1, FRAME)
        x = np.concatenate([self._ctx, frame], axis=1)
        out, self._h, self._c = self._sess.run(None, {"input": x, "h": self._h, "c": self._c})
        self._ctx = frame[:, -self.CONTEXT:]
        return float(np.asarray(out).reshape(-1)[0])


# --------------------------------------------------------------------------- parameters
@dataclass
class Params:
    barge_min_ms: int = 300       # sustained speech before Relay is cut off
    end_silence_ms: int = 800     # silence that ends an utterance
    vad_threshold: float = 0.5    # speech probability to count a frame as speech
    neg_margin: float = 0.15      # inside speech a frame only counts as silence below threshold - margin
    start_min_ms: int = 96        # speech needed to start an utterance while Relay is quiet
    min_utterance_ms: int = 250   # shorter than this (of actual speech) is a click or cough
    preroll_ms: int = 300         # audio kept from before the speech was confirmed
    tail_ms: int = 250            # silence kept after the last word
    max_utterance_sec: float = 60.0
    dip_ms: int = 96              # a pause this short inside the start of speech does not reset it
    headphones: bool = True
    echo_threshold: float = 0.7   # speakers: stricter VAD threshold while Relay is speaking
    echo_barge_min_ms: int = 700  # speakers: longer sustained speech while Relay is speaking
    gain: float = 1.0

    @classmethod
    def from_cfg(cls, d):
        known = cls.__dataclass_fields__
        return cls(**{k: v for k, v in (d or {}).items() if k in known and v is not None})


class Ev(NamedTuple):
    kind: str
    t: float      # wall time the event was produced
    data: dict


# --------------------------------------------------------------------------- echo reference
class EchoReference:
    """Tells Relay's own voice, leaking from speakers into the mic, from you. It keeps the loudness
    envelope (one value per 32 ms frame) of what Relay is playing (the WASAPI loopback) and of the mic. If
    the recent mic envelope follows the playback envelope (same ups and downs, after a small delay) it is
    echo; your own words over it make the two diverge. Best effort, for speakers only: with headphones
    there is nothing to guard against."""

    def __init__(self, window=20, max_lag=8, min_corr=0.85, floor=0.002):
        self.window, self.max_lag, self.min_corr, self.floor = window, max_lag, min_corr, floor
        keep = window + max_lag + 8
        self._ref = collections.deque(maxlen=keep)
        self._mic = collections.deque(maxlen=keep)
        self._buf = np.zeros(0, dtype=np.float32)
        self._lock = threading.Lock()

    @staticmethod
    def _rms(x):
        return float(np.sqrt(np.mean(np.square(x)))) if len(x) else 0.0

    def push_ref(self, pcm):
        """Loopback samples (any chunk size, float32 or int16)."""
        x = np.asarray(pcm)
        if x.dtype == np.int16:
            x = x.astype(np.float32) / 32768.0
        with self._lock:
            self._buf = np.concatenate([self._buf, x.astype(np.float32)])
            while len(self._buf) >= FRAME:
                self._ref.append(self._rms(self._buf[:FRAME]))
                self._buf = self._buf[FRAME:]

    def push_mic(self, frame):
        with self._lock:
            self._mic.append(self._rms(frame))

    def reset(self):
        with self._lock:
            self._ref.clear()
            self._mic.clear()
            self._buf = np.zeros(0, dtype=np.float32)

    def has_reference(self):
        return len(self._ref) >= self.window and max(self._ref) > self.floor

    @staticmethod
    def _corr(a, b):
        a, b = a - a.mean(), b - b.mean()
        d = float(np.sqrt((a @ a) * (b @ b)))
        return float(a @ b) / d if d > 1e-12 else 0.0

    def is_echo(self):
        """True when the last `window` mic frames follow Relay's own playback envelope."""
        with self._lock:
            w = self.window
            if len(self._mic) < w or len(self._ref) < w:
                return False
            mic = np.array(self._mic, dtype=np.float64)
            ref = np.array(self._ref, dtype=np.float64)
        pairs = [(0, b) for b in range(0, self.max_lag + 1)] + [(a, 0) for a in range(1, 5)]
        best = 0.0
        for a, b in pairs:
            if len(mic) - a - w < 0 or len(ref) - b - w < 0:
                continue
            m = mic[len(mic) - a - w:len(mic) - a]
            r = ref[len(ref) - b - w:len(ref) - b]
            if float(np.std(r)) < self.floor * 0.5 or float(np.mean(r)) < self.floor:
                continue  # playback is flat or silent here: it cannot explain anything
            best = max(best, self._corr(m, r))
        return best >= self.min_corr


# --------------------------------------------------------------------------- segmenter
class Segmenter:
    """Frames and speech probabilities in, events out. Time is counted in frames; `now` is only stamped on
    events. playing() says whether Relay is speaking right now (decides how sure we must be it is you)."""

    def __init__(self, params, playing=lambda: False, echo=None):
        self.p = params
        self.playing = playing
        self.echo = echo
        self.pre = collections.deque(maxlen=max(1, int(params.preroll_ms / FRAME_MS)))
        self.reset()

    def reset(self):
        self.pre.clear()
        self.state = "idle"
        self._cand, self._cand_speech, self._dip = [], 0, 0
        self._frames, self._speech_ms, self._sil_ms = [], 0.0, 0.0
        self._barged = False
        self._onset = 0.0
        self._peak = 0.0

    @property
    def in_speech(self):
        return self.state == "speaking"

    @property
    def candidate(self):
        return self.state == "candidate"

    def _need_ms(self, playing):
        if not playing:
            return self.p.start_min_ms
        return self.p.barge_min_ms if self.p.headphones else self.p.echo_barge_min_ms

    def push(self, frame, prob, now=None):
        now = time.time() if now is None else now
        p = self.p
        playing = bool(self.playing())
        strict = playing and not p.headphones
        if self.echo is not None:
            self.echo.push_mic(frame)
        thr = p.echo_threshold if strict else p.vad_threshold
        low = thr - p.neg_margin
        echo = strict and self.echo is not None and self.echo.is_echo()
        out = []
        if self.state == "idle":
            if prob >= thr and not echo:
                self.state = "candidate"
                self._cand = list(self.pre) + [frame]
                self._cand_speech, self._dip, self._onset = 1, 0, now
                self._peak = float(np.max(np.abs(frame)))
                self.pre.clear()
                out += self._maybe_confirm(now, playing)
            else:
                self.pre.append(frame)
            return out
        if self.state == "candidate":
            self._cand.append(frame)
            self._peak = max(self._peak, float(np.max(np.abs(frame))))
            if prob >= low and not echo:  # started above thr; it takes a clear drop to lose it
                self._cand_speech += 1
                self._dip = 0
            else:
                self._dip += 1
                if self._dip * FRAME_MS > p.dip_ms:
                    out.append(Ev("blip", now, {"ms": self._cand_speech * FRAME_MS}))
                    keep = self._cand[-self.pre.maxlen:]
                    self.state, self._cand = "idle", []
                    self.pre.extend(keep)
                    return out
            return out + self._maybe_confirm(now, playing)
        # speaking
        self._frames.append(frame)
        self._peak = max(self._peak, float(np.max(np.abs(frame))))
        if prob >= low and not echo:
            self._speech_ms += FRAME_MS
            self._sil_ms = 0.0
        else:
            self._sil_ms += FRAME_MS
        if playing and not self._barged and self._speech_ms >= self._need_ms(True):
            self._barged = True
            out.append(Ev("barge", now, {"onset": self._onset, "speech_ms": self._speech_ms, "t": now}))
        too_long = len(self._frames) * FRAME_MS >= p.max_utterance_sec * 1000
        if self._sil_ms >= p.end_silence_ms or too_long:
            out += self._finish(now)
        return out

    def _maybe_confirm(self, now, playing):
        need = self._need_ms(playing)
        if self._cand_speech * FRAME_MS < need:
            return []
        self.state = "speaking"
        self._frames = self._cand
        self._cand = []
        self._speech_ms = self._cand_speech * FRAME_MS
        self._sil_ms = self._dip * FRAME_MS
        self._barged = False
        out = [Ev("speech_start", now, {"onset": self._onset, "playing": playing})]
        if playing:
            self._barged = True
            out.append(Ev("barge", now, {"onset": self._onset, "speech_ms": self._speech_ms, "t": now}))
        return out

    def _finish(self, now):
        sil_frames = int(self._sil_ms / FRAME_MS)
        keep_tail = int(self.p.tail_ms / FRAME_MS)
        frames = self._frames[:len(self._frames) - max(0, sil_frames - keep_tail)] if sil_frames else self._frames
        pcm = np.concatenate(frames) if frames else np.zeros(0, dtype=np.float32)
        data = {"pcm": pcm, "onset": self._onset, "end": now, "speech_ms": self._speech_ms,
                "peak": self._peak, "seconds": len(pcm) / RATE}
        self.state, self._frames, self._barged = "idle", [], False
        self.pre.clear()
        if self._speech_ms < self.p.min_utterance_ms:
            return [Ev("blip", now, {"ms": self._speech_ms})]
        return [Ev("utterance", now, data)]


# --------------------------------------------------------------------------- controller
class VoiceMode:
    """The open mic. Frames come from a capture device (capture_factory) or from feed() in tests, are
    gated by the VAD, and the Segmenter's events call back into Relay:

      on_barge(info)       cut Relay's speech now (called from the VAD thread, keep it quick)
      on_speech_start(i)   you began a sentence: Relay should hold new lines until you finish
      on_end_of_speech(i)  you stopped (utterance complete): play the tick
      on_utterance(pcm, i) transcribe and handle it (called from its own thread, in order)
    """

    def __init__(self, params, *, playing, on_barge, on_utterance, on_speech_start=None, on_end_of_speech=None,
                 capture_factory=None, ref_factory=None, vad_factory=StreamingVad, log=lambda *a: None):
        self.params = params
        self.playing = playing
        self.on_barge, self.on_utterance = on_barge, on_utterance
        self.on_speech_start, self.on_end_of_speech = on_speech_start, on_end_of_speech
        self.capture_factory, self.ref_factory = capture_factory, ref_factory
        self.vad_factory = vad_factory
        self.log = log
        self.on = False
        self.suspended = False
        self.holding = False  # set by relay while an unfinished sentence is held for its continuation
        self.echo = None if params.headphones else EchoReference()
        self.vad = None
        self.seg = None
        self._buf = np.zeros(0, dtype=np.float32)
        self._inq = queue.Queue(maxsize=400)  # about 25 s of audio: the VAD thread is never this far behind
        self._uq = queue.Queue()
        self._dev = self._ref_dev = None
        self._threads = []
        self._lock = threading.Lock()
        self.last_barge = None  # (onset wall time, confirmed wall time, flag-set wall time)

    # -- state
    def user_speaking(self):
        s = self.seg
        return bool(self.on and s is not None and (s.in_speech or self.holding))

    def start(self):
        with self._lock:
            if self.on:
                return
            self.vad = self.vad_factory()
            self.seg = Segmenter(self.params, self.playing, self.echo)
            self._buf = np.zeros(0, dtype=np.float32)
            self.suspended = False
            self.holding = False
            self.on = True
            if self.capture_factory is not None:
                self._dev = self.capture_factory(self._on_audio)
            if self.ref_factory is not None and self.echo is not None:
                try:
                    self._ref_dev = self.ref_factory(self._on_ref)
                except Exception as e:  # no loopback device: the stricter gate alone applies
                    self.log("voice_mode: no playback loopback for the echo guard:", e)
            self._threads = [threading.Thread(target=self._loop, daemon=True),
                             threading.Thread(target=self._utterances, daemon=True)]
            for t in self._threads:
                t.start()

    def stop(self):
        with self._lock:
            if not self.on:
                return
            self.on = False
        for dev in (self._dev, self._ref_dev):
            try:
                if dev is not None:
                    dev.close()
            except Exception:
                pass
        self._dev = self._ref_dev = None
        self._inq.put(None)
        self._uq.put(None)
        self.holding = False

    def suspend(self, flag=True):
        """A push-to-talk recording owns the mic: drop frames and forget any half-heard sentence."""
        self.suspended = flag
        if flag and self.seg is not None:
            self.seg.reset()
            self._buf = np.zeros(0, dtype=np.float32)

    # -- audio in
    def _on_audio(self, data):
        try:
            self._inq.put_nowait((bytes(data), time.time()))
        except queue.Full:
            pass  # the VAD thread stalled: dropping audio is better than growing without bound

    def _on_ref(self, data):
        if self.echo is not None:
            self.echo.push_ref(np.frombuffer(bytes(data), dtype=np.int16))

    def _loop(self):
        while True:
            item = self._inq.get()
            if item is None or not self.on:
                return
            data, now = item
            try:
                self.feed(np.frombuffer(data, dtype=np.int16), now)
            except Exception as e:
                self.log("voice_mode: VAD error", repr(e))

    def feed(self, pcm, now=None):
        """Process a chunk of 16 kHz mono audio (int16 or float32). Synchronous; also the test entry."""
        if self.suspended or not self.on:
            return []
        now = time.time() if now is None else now
        x = np.asarray(pcm)
        x = x.astype(np.float32) / 32768.0 if x.dtype == np.int16 else x.astype(np.float32)
        if self.params.gain != 1.0:
            x = np.clip(x * self.params.gain, -1.0, 1.0)
        self._buf = np.concatenate([self._buf, x])
        events = []
        n = len(self._buf)
        i = 0
        while n - i >= FRAME:
            frame = self._buf[i:i + FRAME]
            i += FRAME
            t = now - (n - i) / RATE  # when this frame's last sample was captured
            events += self._frame(frame, t)
        self._buf = self._buf[i:]
        return events

    def _frame(self, frame, t):
        prob = self.vad.prob(frame)
        evs = self.seg.push(frame, prob, t)
        for ev in evs:
            self._dispatch(ev)
        return evs

    def _dispatch(self, ev):
        try:
            if ev.kind == "speech_start":
                if self.on_speech_start:
                    self.on_speech_start(ev.data)
            elif ev.kind == "barge":
                t0 = time.time()
                self.on_barge(ev.data)
                self.last_barge = (ev.data["onset"], ev.t, t0, time.time())
            elif ev.kind == "utterance":
                if self.on_end_of_speech:
                    self.on_end_of_speech(ev.data)
                self._uq.put(ev.data)
        except Exception as e:
            self.log("voice_mode: callback error", ev.kind, repr(e))

    def _utterances(self):
        while True:
            data = self._uq.get()
            if data is None or not self.on:
                return
            try:
                self.on_utterance(data["pcm"], data)
            except Exception as e:
                self.log("voice_mode: utterance error", repr(e))
