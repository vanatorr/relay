"""speak_replies_mode: a chatty session is not read out every 15 seconds."""
import os
import sys
import time

import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
relay = pytest.importorskip("relay")
from fakes_v0 import wait_until  # noqa: E402

SESSIONS = [{"id": "a1", "host": "h1", "name": "olives chat", "cwd": "C:\\code\\olives", "status": "busy", "updated": 0},
            {"id": "b2", "host": "h2", "name": "Relay", "cwd": "C:\\code\\relay", "status": "idle", "updated": 0}]
STATUS = "Background agent 3 finished the texture pass. Nothing else changed in the scene."


@pytest.fixture
def rig(monkeypatch):
    monkeypatch.setattr(relay, "load_sessions", lambda: [dict(s) for s in SESSIONS])
    logs = []
    monkeypatch.setattr(relay, "log", lambda *a: logs.append(" ".join(str(x) for x in a)))
    for k in ("recaps", "replies", "spoken_recap", "spoken_at", "suppressed", "unheard", "digest_timers"):
        relay.state[k].clear()
    relay.state.update(last_speaker=None, attached=None, last_sent=None, lang="en", lang_pinned=False,
                       last_user_turn=0.0, last_unheard_sid=None)
    said = []
    monkeypatch.setattr(relay.speaker, "say", lambda text, **kw: said.append(text))
    ticks = []
    monkeypatch.setattr(relay, "earcon", ticks.append)
    monkeypatch.setattr(relay, "claude_in_front", lambda: False)
    monkeypatch.setattr(relay, "spoken_reply", lambda raw, detailed=False: relay.first_sentences(raw, 2, 300))
    monkeypatch.setitem(relay.CFG, "speak_replies_mode", "smart")
    monkeypatch.setitem(relay.CFG, "speak_min_gap_s", 60)
    monkeypatch.setitem(relay.CFG, "speak_replies", True)
    monkeypatch.setattr(relay, "voice", None)
    yield said, ticks, logs
    for t in list(relay.state["digest_timers"].values()):
        t.cancel()  # a digest timer must not outlive its test and speak during the next one
    relay.state["digest_timers"].clear()


def stop(sid, text):
    relay.handle_event({"hook_event_name": "Stop", "session_id": sid, "cwd": "C:\\code\\olives", "last_assistant_message": text})


def test_first_reply_is_spoken_then_a_burst_is_held_back_with_a_tick(rig):
    said, ticks, logs = rig
    stop("a1", STATUS)
    assert len(said) == 1 and "texture pass" in said[0]
    for i in range(3):
        stop("a1", f"Background agent {i} finished another chunk. Still fine.")
    assert len(said) == 1  # nothing more was spoken
    assert ticks == ["soft", "soft", "soft"]  # a soft tick each, not speech
    assert sum("reply held back" in l and "speak_min_gap_s=60" in l for l in logs) == 3  # each drop logged with its reason
    assert relay.state["suppressed"]["a1"] == 3 and len(relay.state["unheard"]["a1"]) == 3
    assert relay.state["replies"]["a1"][1].startswith("Background agent 2")  # kept for the report


def test_the_gap_is_per_session(rig):
    said, ticks, logs = rig
    stop("a1", STATUS)
    stop("b2", "Relay finished the refactor. The tests pass.")
    assert len(said) == 2


def test_replies_that_need_you_are_always_spoken(rig):
    said, ticks, logs = rig
    stop("a1", STATUS)
    stop("a1", "Done with the migration. Should I run it on production now?")
    stop("a1", "Build is blocked on a missing token.")
    stop("a1", "The test run hit an error in the paywall suite.")
    stop("a1", "I need your approval before I push this.")
    assert len(said) == 5 and ticks == []
    assert any("asks you a question" in l for l in logs)


def test_a_code_sample_with_a_question_mark_is_not_a_question(rig):
    said, ticks, logs = rig
    stop("a1", STATUS)
    stop("a1", "Updated the helper.\n```js\nconst x = a ? b : c;\n```\nAll done.")
    assert len(said) == 1


def test_the_gap_expires(rig, monkeypatch):
    said, ticks, logs = rig
    stop("a1", STATUS)
    relay.state["spoken_at"]["a1"] -= 61
    stop("a1", "Background agent 9 finished.")
    assert len(said) == 2


def test_voice_mode_and_you_just_asked_something_speaks_anyway(rig, monkeypatch):
    said, ticks, logs = rig
    stop("a1", STATUS)

    class On:
        on = True

    monkeypatch.setattr(relay, "voice", On())
    relay.state["last_user_turn"] = time.time() - 10
    stop("a1", "Background agent 4 finished the pass.")
    assert len(said) == 2 and any("you asked something" in l for l in logs)
    relay.state["last_user_turn"] = time.time() - 500
    stop("a1", "Background agent 5 finished the pass.")
    assert len(said) == 2  # long ago: held back again


def test_modes_all_and_off(rig, monkeypatch):
    said, ticks, logs = rig
    monkeypatch.setitem(relay.CFG, "speak_replies_mode", "all")
    for i in range(3):
        stop("a1", f"Background agent {i} finished.")
    assert len(said) == 3
    said.clear()
    monkeypatch.setitem(relay.CFG, "speak_replies_mode", "off")
    stop("a1", "Another one.")
    stop("a1", "Should I continue?")
    assert said == [] and ticks == []  # off is silent, even with no tick
    assert relay.state["replies"]["a1"][1] == "Should I continue?"  # still kept for the report


def test_one_digest_line_when_the_window_closes_and_report_reads_them(rig, monkeypatch):
    said, ticks, logs = rig
    stop("a1", STATUS)
    for i in range(4):
        stop("a1", f"Background agent {i} finished chunk {i}.")
    assert len(said) == 1
    assert "a1" in relay.state["digest_timers"]
    relay.state["digest_timers"]["a1"].cancel()
    relay.flush_digest("a1", "C:\\code\\olives")
    relay.flush_digest("a1", "C:\\code\\olives")  # a second flush in the same window says nothing more
    assert said[1].endswith("Four more updates, say report to hear them.") and len(said) == 2
    assert relay.answer_locally("report") is True
    assert len(said) == 3 and "Background agent 0" in said[2]  # the held replies, read in order
    assert relay.take_unheard()[1] == []  # read once


def test_a_single_held_reply_gets_no_digest(rig):
    said, ticks, logs = rig
    stop("a1", STATUS)
    stop("a1", "One more small thing finished.")
    relay.state["digest_timers"]["a1"].cancel()
    relay.flush_digest("a1", "C:\\code\\olives")
    assert len(said) == 1 and any("digest skipped" in l for l in logs)


def test_notifications_are_never_throttled(rig):
    said, ticks, logs = rig
    stop("a1", STATUS)
    for _ in range(3):
        relay.handle_event({"hook_event_name": "Notification", "notification_type": "permission_prompt",
                            "session_id": "a1", "cwd": "C:\\code\\olives"})
    assert len(said) == 4


def test_the_quiet_file_is_a_hard_override(rig, monkeypatch, tmp_path):
    said, ticks, logs = rig
    flag = tmp_path / ".quiet"
    flag.write_text("", encoding="utf-8")
    monkeypatch.setattr(relay, "QUIET_FLAG", str(flag))
    monkeypatch.setitem(relay.CFG, "speak_replies_mode", "all")  # even 'all' stays silent
    stop("a1", "Should I continue? There is an error.")
    assert said == [] and ticks == []
    assert relay.state["replies"]["a1"][1].startswith("Should I continue")
