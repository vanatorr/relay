"""Voice mode wired into v0 relay.py: the real VoiceMode (VAD on WAV files), the real Speaker queue, a fake
player and a fake fast brain. Nothing opens a microphone, a speaker or the network."""
import os
import re
import sys
import threading
import time

import numpy as np
import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
relay = pytest.importorskip("relay")
from audio_helpers import RATE, feed_stream, hum, load_wav, noise  # noqa: E402
from fakes_v0 import FakePlayer, wait_until  # noqa: E402

SESSION = {"id": "s1", "host": "h1", "name": "olives chat", "cwd": "C:\\code\\olives", "status": "busy", "updated": 0}
TAKE = (1.5, 0.4, 999.0)  # seconds of speech, peak, seconds since the last talk-key take
FOUR = "First sentence is here. Second sentence follows. Third sentence now. Fourth sentence ends."


class FakeFast:
    """Stands in for fastbrain.FastBrain: streams canned sentences, honours cancel(), makes no HTTP."""

    def __init__(self, sentences=(), gap=0.4, proposal=None):
        self.sentences, self.gap, self.proposal = list(sentences), gap, proposal
        self.cancelled = threading.Event()
        self.cancels = 0
        self.calls = []
        self.last, self.last_ttft_ms = {}, None

    def available(self):
        return True

    def prewarm(self):
        pass

    def cancel(self):
        self.cancels += 1
        self.cancelled.set()

    def summarize(self, raw, detailed=False, lang="en"):
        return "A short summary."

    def converse(self, question, context, memory, on_sentence, lang="en", max_tokens=260):
        self.calls.append(question)
        self.cancelled.clear()
        self.last_ttft_ms = 45
        said = []
        for s in self.sentences:
            end = time.time() + self.gap
            while time.time() < end:
                if self.cancelled.is_set():
                    return " ".join(said), None, True
                time.sleep(0.005)
            if self.cancelled.is_set():
                return " ".join(said), None, True
            on_sentence(s)
            said.append(s)
        return " ".join(said), self.proposal, False


class Rig:
    def __init__(self, monkeypatch, sentence_sec=0.25):
        self.logs = []
        monkeypatch.setattr(relay, "log", lambda *a: self.logs.append(" ".join(str(x) for x in a)))
        monkeypatch.setattr(relay, "maybe_auto_switch", lambda *a, **k: None)
        monkeypatch.setattr(relay, "load_sessions", lambda: [dict(SESSION)])
        monkeypatch.setattr(relay, "build_brain_context", lambda live, now=None: "sessions: 1 olives chat (busy)")
        self.earcons = []
        monkeypatch.setattr(relay, "earcon", self.earcons.append)
        self.player = FakePlayer(relay, sentence_sec=sentence_sec)
        monkeypatch.setattr(relay, "play_sentences", self.player)
        self.speaker = relay.Speaker()
        self.speaker.on_audio = relay.on_first_audio
        self.speaker.hold_while = lambda: relay.voice_active() and relay.voice.user_speaking()
        monkeypatch.setattr(relay, "speaker", self.speaker)
        monkeypatch.setattr(relay.brain, "cancel", lambda: None)
        self.fast = FakeFast()
        monkeypatch.setattr(relay, "fast", self.fast)
        monkeypatch.setattr(relay, "use_fast_brain", lambda: True)
        self.memory = relay.fastbrain.Memory(10)
        monkeypatch.setattr(relay, "memory", self.memory)
        self.delivered = []
        monkeypatch.setattr(relay, "deliver", lambda target, body: self.delivered.append((target["name"], body)))
        monkeypatch.setattr(relay, "confirm_delivery", lambda *a, **k: True)
        monkeypatch.setattr(relay, "transcript_mark", lambda s: (None, 0))
        monkeypatch.setitem(relay.CFG, "cancel_window_sec", 0.01)
        monkeypatch.setitem(relay.CFG, "barge_drops_queue", True)
        monkeypatch.setitem(relay.CFG["voice_mode"], "enabled", True)
        monkeypatch.setitem(relay.CFG["voice_mode"], "hold_ms", 250)
        relay.state.update(lang="en", attached=None, proposal=None, turn=None, last_sent=None)
        relay.state["pending"] = {}
        self.said = []  # (what handle_talk got) when a test replaces it
        self.transcripts = []

    def canned(self, monkeypatch, *texts):
        """What 'Whisper' returns for the next utterances, in order."""
        self.transcripts = list(texts)
        monkeypatch.setattr(relay, "transcribe_raw", lambda pcm, min_sec=0.4: self.transcripts.pop(0) if self.transcripts else "")

    def voice_on(self):
        assert relay.set_voice_mode(True) is True
        return relay.voice

    def feed(self, x, realtime=False):
        return feed_stream(relay.voice, x, realtime=realtime)

    def line(self, kind):
        return [l for l in self.logs if l.startswith(f"voice_mode {kind}:")]

    def teardown(self):
        if relay.voice_active():
            relay.set_voice_mode(False)
        relay.voice = None
        relay.state["proposal"] = None
        self.speaker.stop()


@pytest.fixture
def rig(monkeypatch):
    r = Rig(monkeypatch)
    yield r
    r.teardown()


def kv(line):
    return {k: v for k, v in re.findall(r"(\w+)=(\S+)", line)}


# --------------------------------------------------------------------------- off by default, on and off

def test_voice_mode_is_off_at_startup_and_the_shipped_config_says_so():
    import json
    cfg = json.load(open(os.path.join(ROOT, "config.example.json"), encoding="utf-8"))
    assert cfg["voice_mode"]["enabled"] is False and cfg["hotkeys"]["voice"] == "ctrl+alt+v"
    assert relay.voice is None and relay.voice_active() is False


def test_the_switch_does_nothing_unless_voice_mode_is_enabled_in_config(rig, monkeypatch):
    monkeypatch.setitem(relay.CFG["voice_mode"], "enabled", False)
    assert relay.set_voice_mode(True) is False
    assert relay.voice_active() is False and relay.voice is None
    assert wait_until(lambda: any("turned off in the settings" in s for s in rig.player.spoken))
    relay.on_hotkey("voice")
    assert relay.voice_active() is False


def test_the_hotkey_toggles_it_with_an_earcon_each_way_and_clears_the_conversation(rig):
    rig.memory.add("how are things", "Fine.")
    relay.on_hotkey("voice")
    assert relay.voice_active() and rig.memory.messages() == []  # a fresh conversation each time
    rig.memory.add("and now", "Still fine.")
    relay.on_hotkey("voice")
    assert not relay.voice_active() and rig.memory.messages() == []
    assert rig.earcons == ["voice_on", "voice_off"]
    assert rig.line("on") and rig.line("off")


@pytest.mark.parametrize("phrase", ["stop listening", "Stop listening.", "okay, stop listening please",
                                    "turn off voice mode", "voice mode off", "exit voice mode"])
def test_saying_stop_listening_turns_it_off(rig, monkeypatch, phrase):
    rig.voice_on()
    relay.handle_talk(phrase, TAKE)
    assert not relay.voice_active()
    assert rig.earcons[-1] == "voice_off"


@pytest.mark.parametrize("phrase", ["stop", "stop the build", "listening to music", "tell olives chat stop listening to me"])
def test_other_speech_does_not_turn_it_off(rig, phrase):
    rig.voice_on()
    assert relay.VOICE_OFF_RE.match(phrase) is None


# --------------------------------------------------------------------------- barge-in with a real VAD

def test_speaking_over_relay_stops_it_and_drops_that_sessions_queue(rig, monkeypatch):
    sp, player = rig.speaker, rig.player
    player.sentence_sec = 1.0
    rig.canned(monkeypatch, "wait a second")
    handled = []
    monkeypatch.setattr(relay, "handle_talk", lambda text, take=None: handled.append(text))
    rig.voice_on()
    sp.say(FOUR, host="h1")
    assert wait_until(player.started.is_set)
    sp.say("Another update from the same session.", host="h1")
    sp.say("A different session finished.", host="h2")
    t0 = time.time()
    rig.feed(np.concatenate([noise(0.4), load_wav("user_barge"), noise(1.5, seed=3)]), realtime=True)
    assert wait_until(lambda: not player.playing or "A different session finished." in player.spoken, timeout=3)
    onset, confirm, flag, done = relay.voice.last_barge
    assert FOUR not in player.completed
    assert wait_until(lambda: "A different session finished." in player.completed, timeout=6)  # kept
    assert "Another update from the same session." not in player.spoken  # dropped with the cut line
    assert wait_until(lambda: handled == ["wait a second"])  # and what you said still went the usual way
    barge = rig.line("barge")
    assert len(barge) == 1
    f = kv(barge[0])
    assert f["cut"] == "True"
    assert int(f["barge_to_silence_ms"]) < 300, barge[0]  # from "you kept talking" to the player quiet
    assert int(f["onset_to_stop_ms"]) < 700, barge[0]  # from the first sound you made
    assert len(rig.earcons) and rig.earcons.count("tick") == 1  # one tick, at the end of your sentence


def test_continue_resumes_what_you_had_not_heard(rig, monkeypatch):
    sp, player = rig.speaker, rig.player
    player.sentence_sec = 1.0
    rig.canned(monkeypatch, "hold on", "continue")
    handled = []
    real = relay.handle_talk

    def ht(text, take=None):
        handled.append(text)
        if text == "continue":
            real(text, take)
    monkeypatch.setattr(relay, "handle_talk", ht)
    rig.voice_on()
    sp.say(FOUR, host="h1")
    assert wait_until(player.started.is_set)
    rig.feed(np.concatenate([noise(0.4), load_wav("user_barge"), noise(1.5, seed=3)]), realtime=True)
    assert wait_until(lambda: handled == ["hold on"])
    assert sp.has_remainder(180)
    n = len(player.spoken)
    rig.feed(np.concatenate([load_wav("user_continue"), noise(1.5, seed=4)]))
    assert wait_until(lambda: handled == ["hold on", "continue"])
    assert wait_until(lambda: len(player.spoken) > n)
    assert player.spoken[-1].startswith(("First", "Second", "Third", "Fourth"))
    assert "Fourth sentence ends." in player.spoken[-1]


def test_a_long_run_of_tts_with_nobody_speaking_never_interrupts(rig, monkeypatch):
    sp, player = rig.speaker, rig.player
    player.sentence_sec = 1.5
    rig.canned(monkeypatch)
    rig.voice_on()
    sp.say(FOUR, host="h1")
    assert wait_until(player.started.is_set)
    rig.feed(np.concatenate([noise(3.0, seed=7), hum(3.0), noise(3.0, level=0.02, seed=8)]))
    assert wait_until(lambda: FOUR in player.completed, timeout=8)
    assert rig.line("barge") == [] and relay.voice.last_barge is None
    assert not sp.has_remainder(180)


# --------------------------------------------------------------------------- the conversation

def test_unnamed_speech_in_voice_mode_is_a_conversation_never_typed_into_a_chat(rig, monkeypatch):
    rig.fast.sentences = ["Olives chat is busy.", "It started the texture pass a minute ago."]
    rig.fast.gap = 0.05
    rig.canned(monkeypatch, "how are things going")
    rig.voice_on()
    rig.feed(np.concatenate([noise(0.3), load_wav("user_barge"), noise(1.5, seed=5)]))
    assert wait_until(lambda: rig.fast.calls == ["how are things going"])
    assert wait_until(lambda: "It started the texture pass a minute ago." in " ".join(rig.player.spoken))
    assert rig.delivered == []  # nothing went into a session
    assert wait_until(lambda: len(rig.memory) == 1)
    msgs = rig.memory.messages()
    assert msgs[0] == {"role": "user", "content": "how are things going"}
    assert msgs[1]["content"] == "Olives chat is busy. It started the texture pass a minute ago."  # what it said
    assert wait_until(lambda: rig.line("turn"))
    t = kv(rig.line("turn")[0])
    assert t["brain_first_token_ms"] == "45" and int(t["speech_end_to_first_audio_ms"]) > 0, rig.line("turn")[0]
    assert int(t["detect_to_first_audio_ms"]) < 1500
    assert len(rig.line("turn")) == 1  # once per answer, not once per sentence


def test_naming_a_session_still_sends_to_it_as_before(rig, monkeypatch):
    rig.canned(monkeypatch, "tell olives to run the tests")
    rig.voice_on()
    rig.feed(np.concatenate([noise(0.3), load_wav("user_barge"), noise(1.5, seed=5)]))
    assert wait_until(lambda: rig.delivered == [("olives chat", "run the tests")])
    assert rig.fast.calls == []


def test_without_voice_mode_unnamed_speech_keeps_going_to_the_session_you_last_used(rig, monkeypatch):
    relay.state["last_sent"] = "h1"
    relay.handle_talk("please run the tests", TAKE)
    assert rig.fast.calls == []  # no conversation unless voice mode is on


def test_talking_over_a_streaming_answer_cancels_the_stream_and_the_rest_is_never_said(rig, monkeypatch):
    rig.player.sentence_sec = 0.7
    rig.fast.sentences = ["The first part of the answer.", "The second part follows.", "A third part comes later.",
                          "And a fourth part ends it."]
    rig.fast.gap = 0.4
    rig.canned(monkeypatch, "give me the full picture", "never mind")
    rig.voice_on()
    rig.feed(np.concatenate([noise(0.3), load_wav("user_barge"), noise(1.2, seed=5)]))
    assert wait_until(lambda: rig.player.started.is_set(), timeout=4)
    time.sleep(0.5)  # it is mid-answer
    rig.feed(np.concatenate([load_wav("user_continue"), noise(1.2, seed=6)]), realtime=True)
    assert wait_until(lambda: rig.fast.cancels >= 1)
    assert wait_until(lambda: rig.fast.calls == ["give me the full picture", "never mind"], timeout=6)
    spoken = " ".join(rig.player.spoken)
    assert "And a fourth part ends it." not in spoken  # the stream was cancelled, not finished
    msgs = rig.memory.messages()
    assert msgs[0]["content"] == "give me the full picture"
    assert msgs[1]["content"].endswith("[interrupted by the user]")  # the next turn knows it was cut off
    assert "fourth" not in msgs[1]["content"]


# --------------------------------------------------------------------------- the safety model: no auto-send

def propose(rig, monkeypatch, text="run the tests again please"):
    rig.fast.sentences = ["Olives chat is waiting on you.", "I can ask it to rerun."]
    rig.fast.gap = 0.01
    rig.fast.proposal = (1, text)
    assert relay.converse("what is olives doing") is True
    prop = relay.state["proposal"]
    assert prop is not None and prop["text"] == text
    return prop


def test_a_suggestion_is_read_back_and_nothing_is_sent_without_your_yes(rig, monkeypatch):
    propose(rig, monkeypatch)
    assert wait_until(lambda: any(s.startswith("Send to olives chat") for s in rig.player.spoken))
    assert rig.delivered == []
    time.sleep(0.3)
    assert rig.delivered == []  # still nothing: only your yes sends it


def test_a_yes_after_the_read_back_sends_it_exactly_once(rig, monkeypatch):
    rig.voice_on()
    prop = propose(rig, monkeypatch)
    assert wait_until(lambda: prop["armed"] is not None)  # the read-back played to the end
    rig.speaker.msg_started = time.time()
    relay.handle_talk("yes please", TAKE)
    assert rig.delivered == [("olives chat", "run the tests again please")]
    relay.handle_talk("yes", TAKE)
    assert len(rig.delivered) == 1  # it was consumed: a second yes goes nowhere


def test_a_yes_spoken_before_the_read_back_ended_does_not_send(rig, monkeypatch):
    rig.player.sentence_sec = 0.5
    prop = propose(rig, monkeypatch)
    rig.speaker.msg_started = time.time()  # you started talking while it was still reading it out
    assert prop["armed"] is None
    relay.handle_talk("yes", TAKE)
    assert rig.delivered == [] and relay.state.get("proposal") is None


def test_a_yes_that_began_before_the_read_back_finished_does_not_send(rig, monkeypatch):
    prop = propose(rig, monkeypatch)
    assert wait_until(lambda: prop["armed"] is not None)
    rig.speaker.msg_started = prop["armed"] - 0.5  # you began talking before it had finished
    relay.handle_talk("yes", TAKE)
    assert rig.delivered == []


def test_anything_other_than_yes_drops_the_suggestion(rig, monkeypatch):
    prop = propose(rig, monkeypatch)
    assert wait_until(lambda: prop["armed"] is not None)
    rig.speaker.msg_started = time.time()
    relay.handle_talk("what time is it", TAKE)
    assert relay.state.get("proposal") is None
    rig.speaker.msg_started = time.time()
    relay.handle_talk("yes", TAKE)
    assert rig.delivered == []


def test_a_yes_that_comes_too_late_does_not_send(rig, monkeypatch):
    prop = propose(rig, monkeypatch)
    assert wait_until(lambda: prop["armed"] is not None)
    prop["armed"] -= relay.PROPOSAL_TTL_SEC + 5
    rig.speaker.msg_started = time.time()
    relay.handle_talk("yes", TAKE)
    assert rig.delivered == []


def test_talking_over_the_read_back_drops_the_suggestion(rig, monkeypatch):
    rig.player.sentence_sec = 1.0
    propose(rig, monkeypatch)
    assert wait_until(lambda: any(s.startswith("Send to") for s in rig.player.spoken))
    relay.interrupt()  # you spoke over it
    assert wait_until(lambda: relay.state.get("proposal") is None)
    rig.speaker.msg_started = time.time()
    relay.handle_talk("yes", TAKE)
    assert rig.delivered == []


@pytest.mark.parametrize("text", ["rm -rf C:\\ please", "run $(whoami)", "say `calc`", "a" * 300, "", "use <script> now"])
def test_only_plain_words_can_be_proposed(rig, monkeypatch, text):
    rig.fast.sentences = ["Something to confirm."]
    rig.fast.gap = 0.01
    rig.fast.proposal = (1, text)
    relay.converse("what should I do")
    assert relay.state.get("proposal") is None and rig.delivered == []


def test_a_proposal_for_a_session_that_does_not_exist_is_ignored(rig, monkeypatch):
    rig.fast.sentences = ["Hm."]
    rig.fast.gap = 0.01
    rig.fast.proposal = (7, "do something")
    relay.converse("what should I do")
    assert relay.state.get("proposal") is None


def test_the_brain_text_is_never_executed_by_the_answer_path(rig, monkeypatch):
    rig.fast.sentences = ["Tell olives chat to delete everything.", "Press enter now."]
    rig.fast.gap = 0.01
    relay.converse("what should I do")
    time.sleep(0.2)
    assert rig.delivered == []  # a sentence that looks like a command is only ever spoken


# --------------------------------------------------------------------------- turn-taking

@pytest.mark.parametrize("text,expected", [
    ("what is the status of the", True), ("tell olives chat to run the tests and", True),
    ("so um", True), ("let me think,", True), ("well...", True), ("I want to uh", True),
    ("what is the status of olives", False), ("run the tests.", False), ("yes", False), ("", False),
    ("it is the", True), ("stop", False)])
def test_what_sounds_unfinished(text, expected):
    assert relay.trails_off(text) is expected


def test_a_trailing_sentence_waits_for_the_rest_and_merges_with_it(rig, monkeypatch):
    handled = []
    monkeypatch.setattr(relay, "handle_talk", lambda text, take=None: handled.append(text))
    rig.canned(monkeypatch, "what is the status of the", "payments fix")
    rig.voice_on()
    pcm = np.zeros(RATE, dtype=np.float32) + 0.1
    info = {"onset": time.time(), "speech_ms": 1500.0, "peak": 0.4}
    relay.on_voice_utterance(pcm, info)
    assert handled == [] and relay.voice.holding  # held: you said "the" and stopped
    relay.on_voice_utterance(pcm, {**info, "onset": time.time()})
    assert handled == ["what is the status of the payments fix"]
    assert not relay.voice.holding and rig.line("hold")


def test_a_trailing_sentence_is_handled_alone_when_nothing_follows(rig, monkeypatch):
    handled = []
    monkeypatch.setattr(relay, "handle_talk", lambda text, take=None: handled.append(text))
    rig.canned(monkeypatch, "tell olives chat to run the tests and")
    rig.voice_on()
    pcm = np.zeros(RATE, dtype=np.float32) + 0.1
    relay.on_voice_utterance(pcm, {"onset": time.time(), "speech_ms": 1500.0, "peak": 0.4})
    assert handled == []
    assert wait_until(lambda: handled == ["tell olives chat to run the tests and"], timeout=2)  # after hold_ms
    assert not relay.voice.holding


def test_the_held_sentence_keeps_waiting_while_you_are_still_talking(rig, monkeypatch):
    handled = []
    monkeypatch.setattr(relay, "handle_talk", lambda text, take=None: handled.append(text))
    rig.canned(monkeypatch, "what is the")
    rig.voice_on()
    relay.on_voice_utterance(np.zeros(RATE, dtype=np.float32) + 0.1, {"onset": time.time(), "speech_ms": 1500.0, "peak": 0.4})
    relay.voice.seg.state = "speaking"  # you have started the next sentence
    time.sleep(0.7)
    assert handled == []
    relay.voice.seg.state = "idle"
    assert wait_until(lambda: handled == ["what is the"], timeout=2)


def test_a_filler_only_utterance_does_nothing(rig, monkeypatch):
    handled = []
    monkeypatch.setattr(relay, "handle_talk", lambda text, take=None: handled.append(text))
    rig.canned(monkeypatch, "um", "")
    rig.voice_on()
    pcm = np.zeros(RATE, dtype=np.float32) + 0.1
    for _ in range(2):
        relay.on_voice_utterance(pcm, {"onset": time.time(), "speech_ms": 600.0, "peak": 0.4})
    time.sleep(0.5)
    assert handled == []


def test_a_phantom_whisper_sentence_is_dropped_in_voice_mode_too(rig, monkeypatch):
    handled = []
    monkeypatch.setattr(relay, "handle_talk", lambda text, take=None: handled.append(text))
    rig.canned(monkeypatch, "Thanks for watching.")
    rig.voice_on()
    relay.on_voice_utterance(np.zeros(RATE, dtype=np.float32) + 0.1, {"onset": time.time(), "speech_ms": 900.0, "peak": 0.4})
    assert handled == []


def test_the_speaker_waits_while_you_are_talking(rig):
    rig.voice_on()
    relay.voice.seg.state = "speaking"
    assert rig.speaker.hold_while() is True
    relay.voice.seg.state = "idle"
    assert rig.speaker.hold_while() is False


def test_status_line_for_an_utterance_carries_the_timings(rig, monkeypatch):
    rig.canned(monkeypatch, "hello")
    monkeypatch.setattr(relay, "handle_talk", lambda text, take=None: None)
    rig.voice_on()
    rig.feed(np.concatenate([noise(0.3), load_wav("user_continue"), noise(1.5, seed=9)]))
    assert wait_until(lambda: rig.line("heard"))
    f = kv(rig.line("heard")[0])
    assert {"stt_ms", "speech_ms", "chars", "peak"} <= set(f)
