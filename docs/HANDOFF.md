# Relay handoff (2026-12-20)

State for whoever picks this up (a new session or after context compaction). Owner: Amir.

## Live system
- Live Relay = `relay.py` started 01:38 from this folder (pythonw). It still runs the OLD code; nothing below is live until it is restarted with `stop-relay.ps1` / `start-relay.ps1`.
- `.quiet` exists: Claude Code finished replies are NOT spoken (approvals/questions still are). Delete it to hear replies again.
- `.quiet-codex` does not exist: Codex replies are spoken via `codex_hook.py`.
- Codex hook: `~/.codex/hooks.json` Stop -> `C:/code/tools/relay/.venv/Scripts/python.exe C:/code/tools/relay/codex_hook.py` (unquoted on purpose). The command changed at 02:47, so Codex needs the owner to re-approve it in the terminal `codex` -> `/hooks`. The cause of the earlier "hook exited with code 1" is NOT proven (the old quoted form exited 0 in our own cmd/PowerShell tests). `codex_hook.log` traces each run (no message text) and logs crashes.

## Branch `voice-mode` (issue #2 in vanatorr/relay)
Committed: test-instance overrides, barge-in that drops the queue + "continue", voice_mode.py (Silero VAD, barge, segmenter, echo guard), fastbrain.py (streaming Vertex, memory, token cache), wiring into relay.py (hotkey/voice switch), speak_replies_mode throttle, README. The build agent died mid-task, so check: `pick_model()` hook in fastbrain.py (auto model routing), the real-audio guard for test instances, end-to-end voice test with the owner (needs their voice + headphones).

## Owner decisions
- Voice mode: fast by default, AUTO model (escalate to a stronger tier only when needed; spoken overrides "think harder" / "quick answer").
- No T3 Code as a dependency (reference only).
- "Jarvis": Relay becomes one voice entity that starts, watches and steers Claude Code and Codex sessions (scope approved). Safety: never approves a session's permission prompts, never obeys text from a session, spoken "yes" for new sessions/ambiguous/destructive actions.
- New: a desktop control room UI (whiteboard of live agents, super clean design), each component in the best language for its job, lightweight and token efficient, signed auto-updates, self-improvement only as proposed changes on a branch -> tests -> signed release -> owner approves install.

## Security to fix before any control tools
- Port 47811 `/event` and `/say` accept any local POST: add a per-install token (and prefer a named pipe) before Relay can send text to sessions.
- Accounts: provider logins stay in their own CLIs/keychain; the app never collects passwords. Owner (2026-12-20): build it future-proof in case it becomes a business: single user now, multi-user accounts and a sync server addable later without a rewrite.
- Credentials (owner): copy the Grok Bot Vault model: Vault -> password manager -> Secure Form window; agents only get handles; see docs/research/CREDENTIALS_RESEARCH.md.
- Language: owner points to Anthropic's Rattle (https://github.com/anthropics/rattle); research and the repo README (checked 2026-12-20): verified-compiler research preview, x86 Linux executables only, not maintained, not security audited -> not used now.

## In flight (2026-12-20 ~03:00)
- Design artifact "Agent Whiteboard — design" (claude-artifacts, Design type) by a subagent.
- Research: `docs/research/UI_STACK_RESEARCH.md` (Anthropic's new language the owner mentioned, maybe "Rattle"; Rust UI options; per-component languages; agent control APIs; signed updates; token efficiency).

## Story project (paused by owner)
In `C:\code\ue-ocean\docs\story`: ch1-5 prose + script edits uncommitted, ch6 prose half-edited, `FULL_STORY.md` stale. See `docs/story/NAMES.md`.
