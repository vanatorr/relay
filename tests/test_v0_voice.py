"""Tests for v0 spoken summaries, local follow-ups (repeat, what did it say, the report), language
following, phantom transcripts and acknowledgements."""
import os
import sys

import pytest

if sys.platform != "win32":
    pytest.skip("relay.py (v0) is Windows only", allow_module_level=True)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
relay = pytest.importorskip("relay")

SESSIONS = [
    {"id": "a1", "host": "h1", "name": "olives chat 1", "cwd": "C:\\code\\olives-app", "status": "busy", "updated": 0},
    {"id": "b2", "host": "h2", "name": "Relay", "cwd": "C:\\code\\tools\\relay", "status": "idle", "updated": 0},
]
LONG = ("I fixed the paywall layout so the price no longer wraps on small phones. " * 6
        + "Should I also ship it to TestFlight tonight?")


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setattr(relay, "load_sessions", lambda: [dict(s) for s in SESSIONS])
    monkeypatch.setattr(relay, "log", lambda *a: None)
    for k in ("recaps", "replies", "spoken_recap"):
        relay.state[k].clear()
    relay.state.update(last_speaker=None, attached=None, last_sent=None, lang="en", lang_pinned=False)
    relay.speaker.last_said = None
    said = []
    monkeypatch.setattr(relay.speaker, "say", lambda text, **kw: said.append(text))
    monkeypatch.setattr(relay.speaker, "drop_held", lambda: None)
    sent = []
    monkeypatch.setattr(relay, "deliver", lambda *a: sent.append(a))
    monkeypatch.setattr(relay, "paste_text", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(relay, "claude_in_front", lambda: True)
    relay._model["lang"] = ("en", 0.99)
    return said, sent


def fake_summarizer(monkeypatch, answer="Paywall fixed. Ship tonight?", ok=True):
    calls = []

    def ask(question, context, on_sentence, lang="en", quiet=False):
        calls.append((question, context, lang, quiet))
        if ok:
            for part in answer.split(". "):
                on_sentence(part)
        return ok

    monkeypatch.setattr(relay.summarizer, "ask", ask)
    monkeypatch.setattr(relay.summarizer, "enabled", lambda cfg: True)
    return calls


def test_long_reply_is_summarized(monkeypatch):
    calls = fake_summarizer(monkeypatch)
    assert relay.spoken_reply(LONG) == "Paywall fixed Ship tonight?"
    q, ctx, lang, quiet = calls[0]
    assert "short" in q and quiet and lang == "en" and "TestFlight" in ctx


def test_short_reply_is_spoken_as_is(monkeypatch):
    calls = fake_summarizer(monkeypatch)
    assert relay.spoken_reply("Done. Tests pass.") == "Done. Tests pass."
    assert calls == []


def test_failed_summary_falls_back_to_first_sentences(monkeypatch):
    fake_summarizer(monkeypatch, ok=False)
    out = relay.spoken_reply(LONG)
    assert out.startswith("I fixed the paywall layout") and "brain" not in out


def test_summary_input_redacts_and_drops_code():
    t = relay.summary_input("Key sk-abcdefghijklmnop for a@b.com\n```\nrm -rf /\n```\nDone.")
    assert "sk-" not in t and "a@b.com" not in t and "rm -rf" not in t


def test_stop_event_keeps_raw_reply_and_speaks_summary(monkeypatch):
    fake_summarizer(monkeypatch)
    spoken = []
    monkeypatch.setattr(relay, "announce", lambda sid, cwd, text: spoken.append(text))
    relay.handle_event({"hook_event_name": "Stop", "session_id": "a1", "last_assistant_message": LONG})
    assert spoken == ["Paywall fixed Ship tonight?"]
    assert relay.state["replies"]["a1"][1] == LONG


@pytest.mark.parametrize("text", [
    "repeat", "Repeat that.", "Can you repeat that?", "could you repeat that please", "say that again",
    "Sorry, what was that?", "come again?", "What did you say?", "Répète.", "Tu peux répéter ?", "répète ça s'il te plaît",
])
def test_repeat_matches(text):
    assert relay.REPEAT_RE.match(text)


@pytest.mark.parametrize("text", [
    "repeat the tests on the paywall", "what was that bug about", "say hello to the team", "go ahead", "again run the build",
])
def test_repeat_does_not_swallow_messages(text):
    assert not relay.REPEAT_RE.match(text)


def test_repeat_says_last_line_and_sends_nothing(env):
    said, sent = env
    relay.speaker.last_said = "olives chat 1. Paywall fixed."
    relay.handle_talk("Can you repeat that?", take=(2.0, 0.4, 30.0))
    assert said == ["olives chat 1. Paywall fixed."] and sent == []


@pytest.mark.parametrize("text", ["what did it say?", "What did he just say", "what was the reply", "Qu'est-ce qu'il a dit ?"])
def test_what_did_it_say_uses_last_speaker(env, text):
    said, sent = env
    relay.state["last_speaker"] = "h2"
    relay.remember("b2", "Relay restarted.")
    relay.handle_talk(text, take=(2.0, 0.4, 30.0))
    assert said == ["Relay. Relay restarted."] and sent == []


@pytest.mark.parametrize("text", ["tell me the report", "Read me the full reply.", "tell me more", "what's the report?",
                                  "donne-moi les détails"])
def test_report_gives_detailed_summary(env, monkeypatch, text):
    said, sent = env
    calls = fake_summarizer(monkeypatch, answer="All the detail")
    relay.state["last_speaker"] = "h1"
    relay.state["replies"]["a1"] = (1.0, LONG)
    relay.handle_talk(text, take=(2.0, 0.4, 30.0))
    assert said == ["olives chat 1. All the detail"] and sent == []
    assert "detailed" in calls[0][0]


@pytest.mark.parametrize("text,lang", [("Talk to me in English.", "en"), ("speak in french", "fr"),
                                       ("Parle-moi en français.", "fr"), ("Réponds en anglais", "en")])
def test_language_request(env, text, lang):
    said, sent = env
    relay.state["lang"] = "fr" if lang == "en" else "en"
    relay.handle_talk(text, take=(2.0, 0.4, 30.0))
    assert relay.state["lang"] == lang and sent == []


def test_language_follows_confident_detection(env):
    relay._model["lang"] = ("fr", 0.97)
    relay.follow_language("on peut lancer le build maintenant")
    assert relay.state["lang"] == "fr"
    relay._model["lang"] = ("en", 0.6)  # unsure: stays
    relay.follow_language("okay then go for it")
    assert relay.state["lang"] == "fr"
    relay._model["lang"] = ("de", 0.99)  # only English or French
    relay.follow_language("ja das ist gut")
    assert relay.state["lang"] == "fr"


@pytest.mark.parametrize("text", ["Closed Captioning by www.microsoft.com", "Thanks for watching!",
                                  "Subtitles by the Amara.org community", "Sous-titres réalisés par la communauté d'Amara.org"])
def test_phantoms_dropped(env, text):
    said, sent = env
    relay.handle_talk(text, take=(3.0, 0.4, 30.0))
    assert said == [] and sent == []


def test_quiet_take_text_is_phantom(env):
    said, sent = env
    relay.handle_talk("Thank you.", take=(3.0, 0.015, 30.0))
    assert said == [] and sent == []


def test_unknown_on_screen_chat_is_typed_into_without_ack(env):
    said, sent = env
    relay.handle_talk("Go ahead and commit it.", take=(2.0, 0.4, 30.0))
    assert len(sent) == 1 and said == []


def test_shown_chat_gets_a_real_delivery_not_a_blind_paste(env, monkeypatch):
    said, sent = env
    pasted, confirms = [], []
    monkeypatch.setattr(relay, "paste_text", lambda *a, **k: pasted.append(a))
    monkeypatch.setattr(relay, "cancel", type("C", (), {"clear": lambda s: None, "wait": lambda s, t: False})())
    monkeypatch.setattr(relay.winsound, "Beep", lambda *a: None)
    monkeypatch.setattr(relay.speaker, "say_now", lambda t: said.append(t))
    monkeypatch.setattr(relay, "confirm_delivery", lambda *a: confirms.append(a))
    monkeypatch.setattr(relay.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda s: target(*args)})())
    relay.state["shown"] = "h2"  # Relay auto switched to Relay's chat
    relay.handle_talk("So here's the thing about the day count.", take=(20.0, 0.4, 30.0))
    assert pasted == [] and len(sent) == 1 and sent[0][0]["host"] == "h2"
    assert len(confirms) == 1 and relay.state["last_sent"] == "h2"


def _transcript(tmp_path, lines):
    p = tmp_path / "t.jsonl"
    p.write_text("".join(__import__("json").dumps(l) + "\n" for l in lines), encoding="utf-8")
    return str(p)


def test_confirm_delivery_acks_only_when_message_arrives(env, tmp_path):
    said, sent = env
    old = {"type": "user", "message": {"role": "user", "content": "So here's the thing about the day count."}}
    path = _transcript(tmp_path, [old])
    start = __import__("os").path.getsize(path)
    s = {"id": "x", "host": "h2", "name": "Advisor fable"}
    # The same text earlier in the file does not count: only lines written after the send.
    assert relay.confirm_delivery(s, "So here's the thing about the day count.", (path, start), timeout=0.4) is False
    assert "didn't reach Advisor fable" in said[-1] and relay.state["held"][0].startswith("So here")
    with open(path, "a", encoding="utf-8") as f:
        f.write(__import__("json").dumps({"type": "user", "message": {"role": "user", "content": [
            {"type": "text", "text": "So here’s the thing about the day count. More words."}]}}) + "\n")
    said.clear()
    assert relay.confirm_delivery(s, "So here's the thing about the day count.", (path, start), timeout=1) is True
    assert said == ["Passed on."]


def test_confirm_delivery_in_french(env, tmp_path):
    said, sent = env
    relay.state["lang"] = "fr"
    path = _transcript(tmp_path, [])
    relay.confirm_delivery({"id": "x", "host": "h2", "name": "Relay"}, "Vas-y, pousse le code.", (path, 0), timeout=0.6)
    assert said[-1].startswith("Ce message n'est pas arrivé")
    with open(path, "a", encoding="utf-8") as f:
        f.write(__import__("json").dumps({"type": "user", "message": {"content": "Vas-y, pousse le code."}}) + "\n")
    assert relay.confirm_delivery({"id": "x", "host": "h2", "name": "Relay"}, "Vas-y, pousse le code.", (path, 0), timeout=1)
    assert said[-1] == "C'est transmis."


def test_project_chat_has_no_transcript_and_is_acked(env):
    said, sent = env
    assert relay.transcript_path({"id": "project:chan_abc"}) is None
    assert relay.confirm_delivery({"id": "project:chan_abc", "name": "p"}, "hi", (None, 0)) is True
    assert said == ["Passed on."]


def test_short_french_line_uses_french_voice_when_talking_french():
    assert not relay.is_french("C'est transmis.")
    assert relay.is_french("C'est transmis.", lean_fr=True)
    assert not relay.is_french("Passed on, the build is ready.", lean_fr=True)


def test_explicit_language_sticks(env):
    relay.handle_talk("Talk to me in French.", take=(2.0, 0.4, 30.0))
    relay._model["lang"] = ("en", 0.99)
    relay.follow_language("okay now commit everything please")
    assert relay.state["lang"] == "fr"
    relay.handle_talk("Talk to me in English.", take=(2.0, 0.4, 30.0))
    assert relay.state["lang"] == "en"


@pytest.mark.parametrize("text", ["Change the link to www.tryolives.app please.", "Ajoute des sous-titres à la vidéo.",
                                  "Add closed captioning by default to every reel.", "Thanks for watching the build for me."])
def test_real_messages_mentioning_captions_are_sent(env, text):
    said, sent = env
    relay.handle_talk(text, take=(3.0, 0.4, 30.0))
    assert len(sent) == 1


def test_summary_that_stalls_falls_back(monkeypatch):
    import queue as q
    b = relay.Brain(which=lambda n: "claude", prompt="p")
    events = q.Queue()

    class P:
        pid = 1
        stdin = type("S", (), {"write": lambda self, x: None, "flush": lambda self: None})()
        def poll(self):
            return None

    b.proc, b.events = P(), events
    monkeypatch.setattr(b, "restart_async", lambda: None)
    monkeypatch.setattr(relay, "BRAIN_TOTAL_SEC", 0.3)
    delta = {"type": "stream_event", "event": {"type": "content_block_delta",
                                               "delta": {"type": "text_delta", "text": "Half a sentence"}}}
    events.put((1, delta))  # one token, then nothing
    got = []
    assert b.ask("q", "c", got.append, quiet=True) is False and got == []


def test_queued_message_in_busy_session_counts(env, tmp_path):
    said, sent = env
    path = _transcript(tmp_path, [{"type": "queue-operation", "operation": "enqueue",
                                   "content": "Relay delivery test, please ignore this line."}])
    assert relay.confirm_delivery({"id": "x", "host": "h", "name": "R"}, "Relay delivery test, please ignore this line.",
                                  (path, 0), timeout=1)
    assert said == ["Passed on."]
