"""voice_mode.py: the VAD-gated mic. Fixtures are speech made with the local Kokoro voice; nothing here
opens a microphone or a speaker."""
import threading
import time

import numpy as np
import pytest
from audio_helpers import (RATE, delayed, energy_onset, feed_stream, hum, load_wav, noise, silence)

import voice_mode as vmod


class Rig:
    """A VoiceMode with every callback recorded, and a flag standing in for 'Relay is speaking'."""

    def __init__(self, **params):
        self.is_playing = False
        self.barges, self.starts, self.ends, self.utts = [], [], [], []
        self.barge_flag_at = None
        self.vm = vmod.VoiceMode(
            vmod.Params(**params), playing=lambda: self.is_playing, on_barge=self._barge,
            on_utterance=lambda pcm, info: self.utts.append((pcm, info)),
            on_speech_start=self.starts.append, on_end_of_speech=self.ends.append)
        self.vm.on = True
        self.vm.vad = vmod.StreamingVad()
        self.vm.seg = vmod.Segmenter(self.vm.params, self.vm.playing, self.vm.echo)

    def _barge(self, info):
        self.barge_flag_at = time.time()
        self.is_playing = False  # the fake speaker goes quiet the moment it is told to
        self.barges.append(info)

    def feed(self, x, **kw):
        return feed_stream(self.vm, x, **kw)


def kinds(events):
    return [e.kind for e in events]


def test_one_utterance_from_speech_between_silences():
    r = Rig()
    x = np.concatenate([noise(1.0), load_wav("user_barge"), noise(1.5, seed=1)])
    _, evs = r.feed(x)
    assert kinds(evs) == ["speech_start", "utterance"]
    assert not r.barges  # Relay was quiet, so this is just you talking
    pcm, info = r.utts_from(evs) if hasattr(r, "utts_from") else (evs[-1].data["pcm"], evs[-1].data)
    speech = load_wav("user_barge")
    # the segment covers the speech with a little before and after, and not the whole 2.5 s of silence
    assert len(speech) / RATE <= info["seconds"] <= len(speech) / RATE + 0.3 + 0.3 + 0.1
    assert np.max(np.abs(pcm)) > 0.2


def test_preroll_keeps_the_start_of_the_first_word():
    r = Rig()
    speech = load_wav("user_continue")
    lead = 1.0
    _, evs = r.feed(np.concatenate([noise(lead), speech, noise(1.5, seed=2)]))
    pcm = evs[-1].data["pcm"]
    # the segment begins before the energy onset by the preroll (minus VAD confirmation delay)
    onset_in_segment = energy_onset(pcm)
    assert onset_in_segment / RATE >= 0.0 and onset_in_segment / RATE <= 0.31  # some audio precedes the word
    assert evs[-1].data["speech_ms"] >= 500


def test_short_pause_inside_a_sentence_does_not_cut_it_off():
    r = Rig(end_silence_ms=800)
    s = load_wav("user_barge")
    half = len(s) // 2
    x = np.concatenate([noise(0.5), s[:half], noise(0.5, seed=3), s[half:], noise(1.5, seed=4)])
    _, evs = r.feed(x)
    assert kinds(evs).count("utterance") == 1  # a 0.5 s pause is not the end


def test_long_pause_ends_the_utterance():
    r = Rig(end_silence_ms=800)
    s = load_wav("user_barge")
    half = len(s) // 2
    x = np.concatenate([noise(0.5), s[:half], noise(1.4, seed=3), s[half:], noise(1.5, seed=4)])
    _, evs = r.feed(x)
    assert kinds(evs).count("utterance") == 2


def test_end_silence_is_configurable():
    s = load_wav("user_continue")
    x = np.concatenate([noise(0.5), s, noise(0.6, seed=5), s, noise(2.0, seed=6)])
    short = Rig(end_silence_ms=400)
    _, evs = short.feed(x)
    assert kinds(evs).count("utterance") == 2
    long = Rig(end_silence_ms=1500)
    _, evs = long.feed(x)
    assert kinds(evs).count("utterance") == 1


def test_a_click_is_not_an_utterance():
    r = Rig()
    click = np.zeros(int(0.1 * RATE), dtype=np.float32)
    click[:200] = 0.8
    _, evs = r.feed(np.concatenate([noise(1.0), click, noise(2.0, seed=7)]))
    assert "utterance" not in kinds(evs) and "barge" not in kinds(evs)


def test_barge_cuts_speech_and_reports_latency_from_the_speech_onset():
    r = Rig(barge_min_ms=300)
    r.is_playing = True
    speech = load_wav("user_barge")
    lead = 1.0
    x = np.concatenate([noise(lead), speech, noise(1.2, seed=8)])
    onset = energy_onset(x)
    t0, evs = r.feed(x, realtime=True)
    assert "barge" in kinds(evs) and len(r.barges) == 1
    onset_wall = t0 + onset / RATE
    onset_to_flag_ms = (r.barge_flag_at - onset_wall) * 1000
    confirm_to_flag_ms = (r.barge_flag_at - r.vm.last_barge[1]) * 1000
    print(f"\nbarge latency: speech onset -> playback told to stop {onset_to_flag_ms:.0f} ms "
          f"(barge_min_ms=300; of which VAD confirm-to-callback {confirm_to_flag_ms:.1f} ms)")
    # 64 ms for the VAD to see speech, 10 frames (320 ms) of it, the 32 ms frame in flight, and little else
    assert 300 <= onset_to_flag_ms <= 650
    assert confirm_to_flag_ms < 50


def test_barge_needs_the_sustained_speech_not_a_burst():
    r = Rig(barge_min_ms=300)
    r.is_playing = True
    burst = load_wav("user_continue")[:int(0.2 * RATE)]  # 200 ms of speech: shorter than barge_min_ms
    _, evs = r.feed(np.concatenate([noise(1.0), burst, noise(2.0, seed=9)]))
    assert not r.barges
    assert "barge" not in kinds(evs)


def test_barge_min_ms_is_configurable():
    quick = Rig(barge_min_ms=100)
    quick.is_playing = True
    x = np.concatenate([noise(1.0), load_wav("user_barge"), noise(1.2, seed=8)])
    t0, _ = quick.feed(x, realtime=True)
    ms = (quick.barge_flag_at - (t0 + energy_onset(x) / RATE)) * 1000
    print(f"\nbarge latency at barge_min_ms=100: {ms:.0f} ms from speech onset")
    assert len(quick.barges) == 1 and ms < 400


@pytest.mark.parametrize("headphones", [True, False])
@pytest.mark.parametrize("label,make", [
    ("digital silence", lambda s: silence(s)),
    ("room noise", lambda s: noise(s, 0.01, seed=11)),
    ("loud noise", lambda s: noise(s, 0.1, seed=12)),
    ("mains hum", lambda s: hum(s)),
])
def test_a_long_tts_run_with_nobody_speaking_never_interrupts(headphones, label, make):
    r = Rig(headphones=headphones)
    r.is_playing = True
    long_tts_seconds = 20.0  # longer than the 12 s Relay line used elsewhere
    _, evs = r.feed(make(long_tts_seconds))
    assert not r.barges and kinds(evs) == [], f"{label} (headphones={headphones}) caused {kinds(evs)}"


def test_tts_leaking_into_the_mic_does_not_interrupt_when_the_loopback_reference_explains_it():
    tts = load_wav("relay_long")
    r = Rig(headphones=False)
    r.is_playing = True
    bleed = delayed(tts * 0.35, 0.09) + noise(len(tts) / RATE, 0.004, seed=13)
    # feed the loopback (what Relay plays) alongside the mic, as the WASAPI loopback device would
    n = 512
    for i in range(0, len(bleed) - n, n):
        r.vm.echo.push_ref((tts[i:i + n] * 32767).astype(np.int16))
        r.vm.feed((np.clip(bleed[i:i + n], -1, 1) * 32767).astype(np.int16), 1000.0 + i / RATE)
    assert not r.barges, "Relay interrupted itself on its own voice"


def test_without_the_reference_the_speaker_gate_is_stricter_but_a_real_voice_still_barges_in():
    r = Rig(headphones=False, echo_barge_min_ms=700)
    r.is_playing = True
    speech = load_wav("user_barge")  # 3.4 s of loud speech: well above 700 ms
    t0, evs = r.feed(np.concatenate([noise(1.0), speech, noise(1.2, seed=14)]), realtime=True)
    assert len(r.barges) == 1
    ms = (r.barge_flag_at - (t0 + energy_onset(np.concatenate([noise(1.0), speech])) / RATE)) * 1000
    print(f"\nbarge latency with the speaker gate (headphones=false, 700 ms): {ms:.0f} ms from speech onset")
    assert ms >= 700


def test_speech_over_tts_bleed_is_not_explained_by_the_reference():
    tts = load_wav("relay_long")[:RATE * 8]
    user = load_wav("user_barge")
    r = Rig(headphones=False)
    r.is_playing = True
    mic = delayed(tts * 0.3, 0.09)
    mic[RATE * 3:RATE * 3 + len(user)] += user[:len(mic) - RATE * 3] * 1.0
    n = 512
    for i in range(0, len(mic) - n, n):
        r.vm.echo.push_ref((tts[i:i + n] * 32767).astype(np.int16))
        r.vm.feed((np.clip(mic[i:i + n], -1, 1) * 32767).astype(np.int16), 1000.0 + i / RATE)
    assert len(r.barges) == 1, "your voice over Relay's own should still interrupt it"


def test_echo_reference_math():
    ref = vmod.EchoReference()
    tts = load_wav("relay_long")[:RATE * 5]
    for i in range(0, len(tts) - 512, 512):
        ref.push_ref(tts[i:i + 512])
        ref.push_mic(tts[i:i + 512] * 0.4)
    assert ref.is_echo()
    other = vmod.EchoReference()
    user = load_wav("user_barge")
    for i in range(0, min(len(tts), len(user)) - 512, 512):
        other.push_ref(tts[i:i + 512])
        other.push_mic(user[i:i + 512])
    assert not other.is_echo()


def test_suspend_drops_audio_while_a_recording_owns_the_mic():
    r = Rig()
    r.vm.suspend(True)
    _, evs = r.feed(np.concatenate([load_wav("user_barge"), noise(1.5)]))
    assert evs == []
    r.vm.suspend(False)
    _, evs = r.feed(np.concatenate([noise(0.5), load_wav("user_continue"), noise(1.5, seed=3)]))
    assert kinds(evs).count("utterance") == 1


def test_threaded_loop_delivers_utterances_in_order(monkeypatch):
    got = []
    done = threading.Event()

    def on_utt(pcm, info):
        got.append(info["seconds"])
        done.set()

    vm = vmod.VoiceMode(vmod.Params(), playing=lambda: False, on_barge=lambda i: None, on_utterance=on_utt)
    x = np.concatenate([noise(0.5), load_wav("user_continue"), noise(1.5, seed=3)])
    vm.start()
    try:
        for i in range(0, len(x), 512):
            vm._on_audio((np.clip(x[i:i + 512], -1, 1) * 32767).astype(np.int16).tobytes())
        assert done.wait(5.0)
    finally:
        vm.stop()
    assert len(got) == 1 and got[0] > 0.5
