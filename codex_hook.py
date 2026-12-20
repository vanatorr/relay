"""OpenAI Codex hook: forward Codex's Stop event to the local Relay (same /event endpoint as hook.py).

Codex runs this from ~/.codex/hooks.json. Never blocks, never fails. Stop must print JSON on exit 0.
Codex sessions are spoken as "Codex <folder>" so they are not confused with a Claude session in the same folder.
"""
import json
import os
import re
import sys
import urllib.request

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

try:
    if (ev.get("hook_event_name") or "Stop") == "Stop" and not ev.get("stop_hook_active"):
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
