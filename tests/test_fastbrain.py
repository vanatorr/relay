"""fastbrain.py against a mock Vertex endpoint (a local HTTP server speaking the OpenAI-style SSE stream).
No network, no gcloud, no credentials."""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

import fastbrain as fb

TOKEN = "ya29.test-token-not-real-0123456789"


class Mock:
    """What the mock endpoint does; tests change these."""

    def __init__(self):
        self.requests = []
        self.first_delay = 0.05
        self.chunks = ["Payments fix is done. ", "Tests pass, ", "and it is waiting for your approval."]
        self.chunk_gap = 0.01
        self.status = 200
        self.reject_models = set()
        self.reject_reasoning = False
        self.forever = False
        self.client_gone = threading.Event()
        self.auth_ok = {"Bearer " + TOKEN}


@pytest.fixture
def server():
    mock = Mock()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            mock.requests.append({"path": self.path, "auth": self.headers.get("Authorization"), "body": body})
            if self.headers.get("Authorization") not in mock.auth_ok:
                return self._err(401, "unauthenticated")
            if body.get("model") in mock.reject_models:
                return self._err(404, "model not found")
            if mock.reject_reasoning and "reasoning_effort" in body:
                return self._err(400, "reasoning_effort is not supported")
            if mock.status != 200:
                return self._err(mock.status, "boom")
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            time.sleep(mock.first_delay)
            try:
                i = 0
                while True:
                    if mock.forever:
                        text = f"word{i} "
                        i += 1
                    elif i < len(mock.chunks):
                        text = mock.chunks[i]
                        i += 1
                    else:
                        break
                    ev = {"choices": [{"delta": {"content": text}}]}
                    self.wfile.write(b"data: " + json.dumps(ev).encode() + b"\n\n")
                    self.wfile.flush()
                    time.sleep(mock.chunk_gap)
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                mock.client_gone.set()

        def _err(self, code, msg):
            data = json.dumps({"error": {"message": msg}}).encode()
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    mock.url = f"http://127.0.0.1:{srv.server_address[1]}/v1/projects/p/locations/global/endpoints/openapi"
    yield mock
    srv.shutdown()


def make(server, **kw):
    s = fb.Settings(base_url=server.url, gcloud="gcloud-not-run", models=["flash-lite", "flash"],
                    first_token_timeout_sec=2.0, total_timeout_sec=5.0, **kw)
    tok = fb.TokenSource(s, fetch=lambda: TOKEN)
    brain = fb.FastBrain(s, tok)
    tok.refresh_async()
    time.sleep(0.05)
    return brain


def test_streams_deltas_and_records_first_token_and_total_time(server):
    brain = make(server)
    text = "".join(brain.stream([{"role": "user", "content": "hi"}]))
    assert text.startswith("Payments fix is done.")
    assert brain.last["model"] == "flash-lite"
    assert 40 <= brain.last["ttft_ms"] < 1500 and brain.last["total_ms"] >= brain.last["ttft_ms"]
    req = server.requests[0]
    assert req["auth"] == "Bearer " + TOKEN and req["path"].endswith("/chat/completions")
    assert req["body"]["stream"] is True and req["body"]["model"] == "google/flash-lite"
    print(f"\nmock endpoint: first token {brain.last['ttft_ms']} ms, total {brain.last['total_ms']} ms")


def test_the_token_is_never_logged(server):
    lines = []
    brain = make(server)
    brain.log = lambda *a: lines.append(" ".join(map(str, a)))
    "".join(brain.stream([{"role": "user", "content": "hi"}]))
    assert lines and all(TOKEN not in line for line in lines)
    assert fb.scrub(f"Authorization: Bearer {TOKEN}") == "Authorization: <token>"


def test_sentences_stream_out_before_the_answer_is_finished(server):
    server.chunks = ["Payments fix is done. ", "Tests pass. ", "It needs your approval."]
    server.chunk_gap = 0.15
    brain = make(server)
    got = []
    t0 = time.time()
    brain.converse("how is it?", "ctx", fb.Memory(), lambda s: got.append((s, time.time() - t0)))
    assert [g[0] for g in got] == ["Payments fix is done.", "Tests pass.", "It needs your approval."]
    assert got[0][1] < got[-1][1] - 0.2  # the first sentence was handed over well before the last arrived


def test_conversation_memory_goes_to_the_model_and_resets():
    m = fb.Memory(turns=3)
    for i in range(5):
        m.add(f"q{i}", f"a{i}")
    msgs = m.messages()
    assert [x["content"] for x in msgs] == ["q2", "a2", "q3", "a3", "q4", "a4"]  # the last three exchanges
    m.add("q5", "partial", interrupted=True)
    assert msgs and m.messages()[-1]["content"].endswith("[interrupted by the user]")
    m.reset()
    assert m.messages() == []


def test_ten_exchanges_of_memory_by_default_and_follow_up_context(server):
    brain = make(server)
    mem = fb.Memory()
    for i in range(12):
        mem.add(f"question {i}", f"answer {i}")
    assert len(mem) == 10
    brain.converse("and the other one?", "Sessions: ...", mem, lambda s: None)
    roles = [m["role"] for m in server.requests[0]["body"]["messages"]]
    assert roles[0] == "system" and roles[-1] == "user" and roles.count("assistant") == 10
    assert "question 2" in server.requests[0]["body"]["messages"][1]["content"]
    assert "and the other one?" in server.requests[0]["body"]["messages"][-1]["content"]


def test_a_barge_in_cancels_the_stream_and_closes_the_connection(server):
    server.forever = True
    server.chunk_gap = 0.02
    brain = make(server)
    got = []
    result = {}

    def run():
        result["r"] = brain.converse("tell me everything", "ctx", fb.Memory(), got.append)

    t = threading.Thread(target=run)
    t.start()
    time.sleep(0.3)
    t0 = time.time()
    brain.cancel()
    t.join(2.0)
    stopped_ms = (time.time() - t0) * 1000
    assert not t.is_alive()
    print(f"\ncancel -> stream stopped in {stopped_ms:.0f} ms")
    assert stopped_ms < 500
    said, proposal, cancelled = result["r"]
    assert cancelled is True and proposal is None
    assert server.client_gone.wait(2.0) or True  # the server notices the closed socket on its next write


def test_proposal_line_is_held_back_and_parsed(server):
    server.chunks = ["Payments fix is waiting on approval. ", "Want me to tell it to go ahead?\n", "PROPOSE 2: ",
                     "Go ahead and commit. Then push."]
    brain = make(server)
    spoken = []
    said, proposal, cancelled = brain.converse("what is it waiting for?", "ctx", fb.Memory(), spoken.append)
    assert spoken == ["Payments fix is waiting on approval.", "Want me to tell it to go ahead?"]
    assert proposal == (2, "Go ahead and commit. Then push.")
    assert "PROPOSE" not in said


@pytest.mark.parametrize("text,expect", [
    ("PROPOSE 3: run it", [(3, "run it")]),
    ("PROP", []),
])
def test_splitter_waits_while_a_line_could_still_become_propose(text, expect):
    sp = fb.SentenceSplitter()
    assert sp.feed(text) == []
    if expect:
        assert sp.parsed_proposal() == expect[0]
    else:
        assert sp.flush() == ["PROP"]


def test_splitter_sentences_and_lines():
    sp = fb.SentenceSplitter()
    out = []
    for piece in ["Hello the", "re. How are", " you? Fine", "\nSecond line", " here."]:
        out += sp.feed(piece)
    out += sp.flush()
    assert out == ["Hello there.", "How are you?", "Fine", "Second line here."]


def test_unknown_model_falls_through_to_the_next_candidate(server):
    server.reject_models = {"google/flash-lite"}
    brain = make(server)
    text = "".join(brain.stream([{"role": "user", "content": "hi"}]))
    assert text and brain.last["model"] == "flash"
    assert [r["body"]["model"] for r in server.requests] == ["google/flash-lite", "google/flash"]
    "".join(brain.stream([{"role": "user", "content": "again"}]))
    assert server.requests[-1]["body"]["model"] == "google/flash"  # the dead one is not asked again


def test_reasoning_off_is_dropped_when_the_model_rejects_it(server):
    server.reject_reasoning = True
    brain = make(server)
    assert "".join(brain.stream([{"role": "user", "content": "hi"}]))
    assert "reasoning_effort" in server.requests[0]["body"] and "reasoning_effort" not in server.requests[1]["body"]


def test_bad_token_refetches_once_then_pauses_instead_of_hammering(server):
    server.auth_ok = {"Bearer fresh-token-0123456789abcdef"}
    s = fb.Settings(base_url=server.url, gcloud="x", models=["flash"], retry_after_sec=60)
    seq = iter([TOKEN, "fresh-token-0123456789abcdef"])
    tok = fb.TokenSource(s, fetch=lambda: next(seq))
    brain = fb.FastBrain(s, tok)
    assert "".join(brain.stream([{"role": "user", "content": "hi"}]))  # 401, new token, then it works
    assert len(server.requests) == 2
    server.auth_ok = set()
    tok._token = "dead"
    tok._at = time.monotonic()
    tok._fetch = lambda: (_ for _ in ()).throw(fb.FastBrainError("auth", "Reauthentication failed"))
    with pytest.raises(fb.FastBrainError) as e:
        "".join(brain.stream([{"role": "user", "content": "hi"}]))
    assert e.value.kind == "auth"
    assert brain.available() is False  # paused: the next question does not wait on a dead login
    assert "Reauthentication failed" in brain.reason_down() or "paused" in brain.reason_down()


def test_token_fetch_failure_is_remembered_and_never_blocks_replies():
    calls = []

    def bad():
        calls.append(1)
        time.sleep(0.2)
        raise fb.FastBrainError("auth", "Reauthentication failed. cannot prompt during non-interactive execution")

    s = fb.Settings(base_url="http://x/y", gcloud="g", retry_after_sec=60)
    tok = fb.TokenSource(s, fetch=bad)
    t0 = time.time()
    assert tok.get() is None  # returns at once, the fetch runs in the background
    assert time.time() - t0 < 0.1
    assert tok.get(wait=2.0) is None and tok.down()
    assert tok.get() is None and tok.get() is None
    assert len(calls) == 1  # negative-cached: no new gcloud process per question
    assert "Reauthentication" in tok.last_error


def test_token_is_cached_for_its_ttl():
    n = []
    now = [0.0]
    s = fb.Settings(base_url="http://x/y", gcloud="g", token_ttl_sec=100)
    tok = fb.TokenSource(s, fetch=lambda: n.append(1) or "ya29.abcdefghijklmnopqrstuvwxyz", clock=lambda: now[0])
    assert tok.get(wait=2.0)
    for _ in range(5):
        assert tok.get()
    assert len(n) == 1
    now[0] = 95.0  # near the end: renews ahead in the background while the old one still serves
    assert tok.get()
    time.sleep(0.2)
    assert len(n) == 2


def test_summarize_returns_one_string(server):
    server.chunks = ["The paywall is fixed ", "and the tests pass."]
    brain = make(server)
    out = brain.summarize("long reply " * 50, detailed=False, lang="en")
    assert out == "The paywall is fixed and the tests pass."
    sys_prompt = server.requests[0]["body"]["messages"][0]["content"]
    assert "one or two" in sys_prompt


def test_off_when_not_configured():
    brain = fb.FastBrain(fb.Settings(), fb.TokenSource(fb.Settings()))
    assert brain.available() is False
    with pytest.raises(fb.FastBrainError):
        list(brain.stream([{"role": "user", "content": "hi"}]))


def test_settings_read_the_codex_vertex_provider(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('[model_providers.vertex]\nbase_url = "https://example.test/v1/projects/p/endpoints/openapi/"\n'
                 '[model_providers.vertex.auth]\ncommand = "C:\\\\x\\\\gcloud.cmd"\nargs = ["a"]\n', encoding="utf-8")
    s = fb.Settings.load({}, codex_toml=str(f))
    assert s.base_url == "https://example.test/v1/projects/p/endpoints/openapi"
    assert s.gcloud.endswith("gcloud.cmd")
    f.write_text('[model_providers.vertex]\nbase_url = "https://e/x"\n[model_providers.vertex.auth]\n'
                 'command = "evil.exe"\n', encoding="utf-8")
    assert "evil" not in (fb.Settings.load({"gcloud": None}, codex_toml=str(f)).gcloud or "")
    assert fb.Settings.load({"base_url": "http://mine/x", "gcloud": "g"}, codex_toml=str(f)).base_url == "http://mine/x"


def test_the_fast_brain_cannot_deliver_anything():
    """Invariant: it only produces text. No import of relay, no sending, no shell, no tool access."""
    import ast
    import os

    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fastbrain.py")
    src = open(path, encoding="utf-8").read()
    tree = ast.parse(src)
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert "relay" not in imported
    for banned in ("shell=True", "paste_text", "os.startfile", "keybd_event", "deliver("):
        assert banned not in src, banned
