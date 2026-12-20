"""OpenAI Codex hook: forward Codex's Stop event to the local Relay (same /event endpoint as hook.py).

Codex runs this from ~/.codex/hooks.json. Never blocks, never fails. Stop must print JSON on exit 0.
Codex sessions are spoken as "Codex <folder>" so they are not confused with a Claude session in the same folder.
"""
import json
import os
import re
import sys
import traceback
import urllib.request


def _never_fail(etype, evalue, tb):
    """Any crash is logged and Codex still gets a clean '{}' with exit 0 (a failing hook shows an error in Codex)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex_hook.log"), "a", encoding="utf-8") as f:
            f.write("CRASH " + "".join(traceback.format_exception(etype, evalue, tb)))
    except Exception:
        pass
    try:
        sys.stdout.write("{}\n")
        sys.stdout.flush()
    except Exception:
        pass
    os._exit(0)


sys.excepthook = _never_fail

try:
    raw = sys.stdin.buffer.read()
except Exception:
    raw = b""


def _unescape(s):
    try:
        return json.loads('"' + s + '"')
    except Exception:
        return s


ev = None
try:
    ev = json.loads(raw.decode("utf-8", errors="replace"))
except Exception:
    # Codex on Windows can cut the payload mid-string when the reply has non-ASCII text; salvage the fields.
    text = raw.decode("utf-8", errors="replace")

    def grab(key):
        m = re.search(r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)' % key, text)
        return _unescape(m.group(1)) if m else ""

    ev = {
        "hook_event_name": grab("hook_event_name") or "Stop",
        "session_id": grab("session_id"),
        "cwd": grab("cwd"),
        "last_assistant_message": grab("last_assistant_message"),
    }

try:  # debug trace (no message text): proves whether Codex ran this hook and what it sent
    import time as _t
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "codex_hook.log"), "a", encoding="utf-8") as _f:
        _f.write("%s bytes=%d event=%s keys=%s msg_len=%d\n" % (
            _t.strftime("%H:%M:%S"), len(raw), ev.get("hook_event_name"), ",".join(sorted(ev.keys()))[:120],
            len(ev.get("last_assistant_message") or "")))
except Exception:
    pass

try:
    # Codex has its own off-switch (.quiet-codex) so silencing Claude's replies (.quiet) does not mute Codex; RELAY_QUIET=1 silences one run (agents driving codex exec).
    quiet = os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".quiet-codex")) or bool(os.environ.get("RELAY_QUIET"))
    if (ev.get("hook_event_name") or "Stop") == "Stop" and not ev.get("stop_hook_active") and not quiet:
        cwd = ev.get("cwd") or ""
        folder = os.path.basename(cwd.rstrip("\\/")) or "session"
        out = {
            "hook_event_name": "Stop",
            "session_id": "codex-" + str(ev.get("session_id") or "unknown"),
            "cwd": os.path.join(os.path.dirname(cwd.rstrip("\\/")) or ".", "Codex " + folder),
            "last_assistant_message": ev.get("last_assistant_message") or "",
        }
        req = urllib.request.Request(
            "http://127.0.0.1:%s/event" % os.environ.get("RELAY_PORT", "47811"),
            data=json.dumps(out).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=0.5).read()
except Exception:
    pass

print("{}")
sys.exit(0)
