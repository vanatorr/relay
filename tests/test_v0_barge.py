"""Barge-in that drops (v0 Speaker): speaking over Relay stops it now, drops the cut line and that
session's queued lines, keeps other sessions' lines, and "continue" resumes what you had not heard."""
import os
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
relay = pytest.importorskip("relay")
from fakes_v0 import FakePlayer, wait_until  # noqa: E402

FOUR = "First sentence is here. Second sentence follows. Third sentence now. Fourth sentence ends."


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(relay, "log", lambda *a: None)
    monkeypatch.setattr(relay, "maybe_auto_switch", lambda *a, **k: None)
    player = FakePlayer(relay)
    monkeypatch.setattr(relay, "play_sentences", player)
    sp = relay.Speaker()
    monkeypatch.setattr(relay, "speaker", sp)
    monkeypatch.setattr(relay.brain, "cancel", lambda: None)
    relay.state["lang"] = "en"
    monkeypatch.setitem(relay.CFG, "barge_drops_queue", True)
    return sp, player


def test_barge_drops_cut_line_and_that_sessions_queue_but_not_others(rig):
    sp, player = rig
    sp.say(FOUR, host="hA")
    assert wait_until(player.started.is_set)
    sp.say("Another update from the same session.", host="hA")
    sp.say("A different session finished.", host="hB")
    time.sleep(0.3)  # a sentence or so of the first line has played
    assert relay.interrupt() is True
    # the cut line stopped, the same session's queued line is gone, the other session's survives
    assert wait_until(lambda: not player.playing)
    assert wait_until(lambda: "A different session finished." in player.completed)
    assert "Another update from the same session." not in player.spoken
    assert FOUR not in player.completed


def test_barge_keeps_what_was_not_heard_for_continue(rig):
    sp, player = rig
    sp.say(FOUR, host="hA")
    assert wait_until(player.started.is_set)
    sp.say("Queued from the same session.", host="hA")
    time.sleep(0.4)  # first sentence done, second in progress
    relay.interrupt()
    assert wait_until(lambda: not player.playing)
    text, host, tag, _ = sp.remainder
    assert host == "hA"
    assert text.startswith("Second sentence follows.")  # the sentence cut mid-way restarts
    assert "First sentence is here." not in text
    assert "Fourth sentence ends." in text and "Queued from the same session." in text
    assert relay.answer_locally("Continue.") is True
    assert wait_until(lambda: len(player.completed) >= 1)
    assert player.completed[-1].startswith("Second sentence follows.")
    assert sp.remainder is None


@pytest.mark.parametrize("phrase", ["continue", "Go on.", "carry on please", "keep going", "okay, continue"])
def test_continue_phrases_resume(rig, phrase):
    sp, player = rig
    sp.remainder = ("The rest of it.", "hA", None, time.time())
    assert relay.answer_locally(phrase) is True
    assert wait_until(lambda: player.completed == ["The rest of it."])


def test_continue_without_a_cut_line_is_left_for_the_session(rig):
    sp, player = rig
    assert relay.answer_locally("continue") is False  # nothing was cut off: it goes to a session
    sp.remainder = ("Old.", "hA", None, time.time() - 1000)
    assert relay.answer_locally("continue") is False  # too old


def test_barge_when_nothing_is_playing_does_nothing(rig):
    sp, player = rig
    sp.say("Queued for later.", host="hA")
    assert wait_until(lambda: player.completed == ["Queued for later."])
    assert relay.interrupt() is False
    assert sp.remainder is None


def test_barge_during_the_auto_switch_window_skips_the_line(rig, monkeypatch):
    sp, player = rig

    def slow_switch(*a, **k):
        time.sleep(0.15)

    monkeypatch.setattr(relay, "maybe_auto_switch", slow_switch)
    sp.say(FOUR, host="hA")
    assert wait_until(lambda: sp.current is not None)
    assert relay.interrupt() is True  # picked up, switching chats, not yet audible
    time.sleep(0.4)
    assert player.spoken == []  # the stop flag was not cleared by the line starting afterwards
    assert sp.remainder[0].startswith("First sentence is here.")


def test_brain_answers_are_dropped_together(rig):
    sp, player = rig
    sp.say("Answer sentence one. Answer sentence two.", tag="brain")
    assert wait_until(player.started.is_set)
    sp.say("Answer sentence three.", tag="brain")
    sp.say("Passed on.", keep=False)  # an acknowledgement is not part of the answer
    time.sleep(0.1)
    relay.interrupt()
    assert wait_until(lambda: "Passed on." in player.completed)
    assert "Answer sentence three." not in player.spoken


def test_old_behaviour_kept_when_barge_drops_queue_is_false(rig, monkeypatch):
    sp, player = rig
    monkeypatch.setitem(relay.CFG, "barge_drops_queue", False)
    sp.say(FOUR, host="hA")
    assert wait_until(player.started.is_set)
    sp.say("Queued from the same session.", host="hA")
    time.sleep(0.1)
    relay.interrupt()
    assert wait_until(lambda: "Queued from the same session." in player.completed)
    assert sp.remainder is None
    assert player.spoken.count(FOUR) == 2  # the cut line was replayed once afterwards


def test_after_hook_reports_cut_and_complete(rig):
    sp, player = rig
    seen = []
    sp.say("Short line.", host="hA", after=seen.append)
    assert wait_until(lambda: seen == [False])
    sp.say(FOUR, host="hA", after=seen.append)
    assert wait_until(player.started.is_set)
    time.sleep(0.05)
    relay.interrupt()
    assert wait_until(lambda: seen == [False, True])
