# Relay

[![ci](https://github.com/vanatorr/relay/actions/workflows/ci.yml/badge.svg)](https://github.com/vanatorr/relay/actions/workflows/ci.yml)

**A voice for your Claude Code sessions. They tell you what they need, you answer out loud, and your words land in the right one.**

```
Relay:  Payments fix. Tests pass. Want me to commit?
You:    Tell payments fix to commit and push.
Relay:  (a soft tick, then it sends)
```

If you run several Claude Code sessions at once, you know the cost: one finished ten minutes ago, one is waiting for a yes, and you only find out when you switch windows. Relay reads out what each session reports, in one short sentence, and delivers what you say to the session you mean. Speech recognition and the default voice run on your machine. No account, no API key, no audio leaves your computer.

- **Hands off the keyboard.** Hold a key, talk, let go. Delivery takes about two seconds.
- **Any language.** Speech recognition is Whisper, which understands about 100 languages and detects the language each time you talk.
- **Never guesses.** If it is not clear which session you meant, Relay asks "Which one?" and waits. It does not pick for you.
- **Each session has a name and a number.** Names are only spoken when the speaker changes, so a conversation sounds like one.
- **Never loses an update.** If a session finishes while you are talking, Relay waits until you are done, then tells you.
- **Dictation anywhere.** A second key types what you say into whatever app has focus, without sending it to a session.

## Two versions

| | Status | Platforms | Start with |
|---|---|---|---|
| **v0** (`relay.py`) | Tested, used daily | Windows | [Quick start (v0)](#quick-start-v0-windows) |
| **v1** (`relayvox` package) | **Preview.** Adds wake word, automatic end of speech and spoken status questions. | Windows, macOS, Linux | [Relay v1](#relay-v1-preview) |

v1 is tested in CI on Windows, macOS and Linux, but it has not yet been run end to end on real hardware. macOS and Linux are untested on hardware. If you want something that works today, use v0.

## Quick start (v0, Windows)

You need the Claude desktop app (Code tab), Python 3.10 or newer, and a microphone. An NVIDIA GPU makes speech recognition near-instant. The CPU works too.

```powershell
git clone https://github.com/vanatorr/relay
cd relay
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python install_hooks.py
.\.venv\Scripts\python relay.py
```

`install_hooks.py` adds three small hooks to `~/.claude/settings.json` and keeps a backup at `settings.json.before-relay`. Every session you open after that can talk. You will hear "Relay is on." when it starts. The Whisper model (about 1.6 GB) downloads once on first run.

For a better voice, install Kokoro (local and free):

```powershell
.\.venv\Scripts\python -m pip install kokoro-onnx
```

Download `kokoro-v1.0.onnx` and `voices-v1.0.bin` from the [kokoro-onnx releases](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) into a `models` folder next to `relay.py`, then add `{ "tts": "kokoro" }` to a `config.json`.

### Everyday use (v0)

| Key | What it does |
|---|---|
| Ctrl+Shift+Space | Talk to a session. Press, speak, press again to send. |
| Ctrl+Alt+D | Dictate into whatever app has focus, without sending. |
| Ctrl+Alt+X | Stop speaking, or cancel a message before it sends. |
| Ctrl+Alt+N | Mute or unmute. |
| Ctrl+Alt+V | Voice mode on or off (hands-free; off until you switch it on in the config, see below). |

What you can say:

- **"Tell payments fix to commit it and push."** One message to that session. A close match on the name is enough.
- **"Talk to docs site."** Everything you say goes there until you switch.
- **Anything else** goes to the session on screen, or the one you last talked to.
- **"Auto switch on"** or **"auto switch off"** (also "turn off auto switch") changes whether the speaking session's chat opens, until Relay restarts.
- **"What did payments say?"**, **"status"**, **"where's docs at?"** are answered by Relay from the last few lines each session spoke. Nothing is sent to a session.
- **"Relay, what is blocking the release?"** (also "Hey Relay", "brain, ...") asks a small Claude Haiku process started by Relay through your own `claude` login, with no tools. Set `brain_enabled` to false to turn it off; it is off automatically if `claude` is not on PATH. It sees only session names, status and the last spoken lines.
- If Relay asks who to send a message to, it holds the message for a minute: say the session name, or "tell payments fix", to send it.
- **"List sessions"** reads out what is open. **"Be quiet"** stops speech.
- **"Repeat that"**, **"what did it say?"** and **"tell me the report"** (also in French: "répète", "qu'est-ce qu'il a dit", "donne-moi les détails") are answered by Relay: the last thing it said, the latest reply's summary, or a longer walk through that reply. Only whole short phrases count; anything longer is sent as usual.
- **"Talk to me in French"** or **"parle-moi en anglais"** switches the language Relay speaks. It also follows the language you speak when Whisper is confident.

Each session reply is spoken as a short summary in full sentences, made by a second warm Haiku process (`summarize_replies`). Short replies are spoken as written. After a message is sent Relay says "Passed on." Subtitle credits that Whisper invents on silence ("Closed Captioning by ...", "Thanks for watching") and anything heard in a take that never rose above room noise are dropped, never sent.

When the target changes, Relay says "To payments fix." first, so a wrong target is heard before it is sent, with a moment to cancel.

### Voice mode (v0, off by default)

Hands-free and interruptible, like the voice modes in Claude and ChatGPT. The microphone stays open while it is on, a voice detector (Silero, shipped with faster-whisper) hears when you speak, and Whisper only ever sees those spoken sentences.

Turn it on in `config.json`, restart Relay, then press **Ctrl+Alt+V** (`hotkeys.voice`) or say "start listening". It is off at every start, and it stays off unless `voice_mode.enabled` is `true`:

```json
{ "voice_mode": { "enabled": true }, "fast_brain": "vertex" }
```

- **Interrupting.** Speak over Relay (about 300 ms of speech, `voice_mode.barge_min_ms`) and it stops at once. What it was saying and the other lines queued from that session are dropped, not read later (`barge_drops_queue`, also true for the talk keys). Say **"continue"**, "go on" or "carry on" within three minutes and it resumes with what you had not heard. A streaming answer is cancelled too.
- **Turn-taking.** A sentence ends after about 800 ms of silence (`end_silence_ms`) and a short tick tells you it was heard. A sentence that trails off ("um", "and", "to", a comma) waits `hold_ms` (1 s) for the rest and is joined with it.
- **What happens to what you say.** It goes through the same path as the talk keys. "Tell payments fix to commit" still sends to that session. Anything that names no session is a conversation with Relay (`voice_mode.unnamed_to`, `"brain"` by default; use `"session"` to send it to the session in front instead). The conversation remembers the last 10 exchanges and forgets them when you turn voice mode off.
- **Suggestions are never sent on their own.** The brain may suggest a message ("ask payments fix to rerun the tests"). Relay reads it back and sends it only if your next whole utterance is "yes", spoken after the read-back finished, within 20 seconds. Anything else drops it.
- **Stop listening.** Say "stop listening" or press the hotkey. A short chime plays each way.
- **Speakers.** `voice_mode.headphones` is `true` by default. With speakers (`false`) a stricter gate applies while Relay talks (longer speech needed, `echo_barge_min_ms`, higher `echo_threshold`), and if `voice_mode.loopback` (or `dictate_loopback`) names your playback device, what Relay plays is compared with what the mic hears so its own voice is not taken for yours. Headphones are still the reliable way.
- **Fast brain.** `fast_brain: "vertex"` makes spoken summaries and conversation answers come from a streaming Gemini Flash call on your own Vertex project (the base URL and `gcloud` come from your Codex `[model_providers.vertex]` entry unless you set `vertex.base_url` and `vertex.gcloud`). It signs in with `gcloud`; if it cannot, or a call fails, Relay says nothing about it and uses the warm Haiku processes (`"haiku"`, the default). `python fastbrain.py --measure` prints first-token and total time. If gcloud asks you to sign in again, run `gcloud auth application-default login` once.
- **Log.** `relay.log` gets one `voice_mode` line per event: `barge` (onset to stop, stop to silent), `heard` (speech and transcription time), `turn` (end of your sentence to first audio, brain first token).

Quiet the background agents too: `speak_replies_mode` is `"smart"` by default. A reply that follows another from the same session within `speak_min_gap_s` (60) is held back with a soft tick, kept for "report", and summed up in one line when the window closes. Replies that ask you something, need you, ask for approval, are blocked or report an error are always spoken, and so is anything right after you asked. `"all"` speaks every reply, `"off"` none. An empty file named `.quiet` next to `relay.py` silences all session replies at once.

### Settings (v0)

Put only what you want to change in `config.json` next to `relay.py`. Defaults are in `config.example.json`. Restart Relay after changing them.

```json
{ "tts": "kokoro", "kokoro_voice": "bf_emma", "mic": "part of your mic's name", "hotkeys": { "talk": "f8" } }
```

| Setting | What it does |
|---|---|
| `tts` | `"kokoro"` (local neural voice, recommended), `"windows"` (built in, offline), `"edge"` (free Microsoft voices, online) or `"elevenlabs"` (needs `ELEVENLABS_API_KEY` in a `.env` file). |
| `kokoro_voice`, `kokoro_voice_fr`, `kokoro_speed` | Kokoro voice (`bm_george`, `bm_lewis`, `bf_emma`, `af_heart`, `ff_siwis` for French, ...) and speed. |
| `sentence_pause_ms`, `paragraph_pause_ms` | Silence between spoken sentences (default 280) and after a paragraph, list or heading (default 600). Each sentence is synthesized separately, so the next one is ready while the current one plays. |
| `auto_switch` | `true` by default. When a session starts speaking, open its chat so you see what it is talking about. Skipped when that chat is already on screen, while you are recording, and for replays. Say "auto switch off" or "auto switch on" to change it until Relay restarts. |
| `auto_switch_only_when_claude_in_front` | `true` by default: only switch while the Claude window is in front, so another app never loses focus. |
| `mic` | Part of your microphone's name. Quiet mics are boosted automatically. |
| `whisper_model` | Default `large-v3-turbo`. Use `small` on slower PCs. |
| `whisper_language` | `null` detects the language each time. `"en"` or `"fr"` locks it. |
| `summarize_replies` | `true` by default: speak a Haiku summary of long replies. `false` speaks the first `max_sentences` sentences (default 10), up to `max_chars` characters (default 1500). |
| `speak_language` | Language Relay starts in, `"en"` or `"fr"`. |
| `ack_after_send` | `true` by default: say "Passed on." after a message is sent. |
| `max_record_sec` | A recording left open longer than this (default 180) is dropped, so a stray press never holds updates back. |
| `speak_when_claude_focused` | `true` by default. `false` plays a chime instead while the Claude window is in front. |
| `cancel_window_sec` | How long you have to cancel before a message sends. |
| `hotkeys` | Any key, or ctrl/alt/shift/win plus a key. |
| `barge_drops_queue` | `true` by default: speaking over Relay drops the line it was saying and that session's queued lines (say "continue" to resume). `false` brings back the old behaviour of finishing the queue. |
| `fast_brain`, `vertex` | `"haiku"` (default) or `"vertex"`. `vertex.models` (tried in order), `vertex.account` (a gcloud account), `vertex.first_token_timeout_sec`, `vertex.total_timeout_sec`. |
| `voice_mode` | `enabled`, `headphones`, `barge_min_ms`, `end_silence_ms`, `hold_ms`, `vad_threshold`, `min_utterance_ms`, `loopback`, `unnamed_to`, `history_turns`, `tick`. Defaults and comments are in `config.example.json`. |
| `speak_replies_mode`, `speak_min_gap_s` | How chatty replies are (see Voice mode): `"smart"`, `"all"` or `"off"`, and the gap in seconds. |
| `whisper_device` | `"auto"` (GPU, else CPU), `"cuda"`, `"cpu"` or `"none"`. |
| `cuda_dll_dir` | A folder with `cublas64_12.dll` and cuDNN 9, if Whisper cannot find your CUDA libraries. |

To run it in the background use `.\start-relay.ps1`. To stop it, `.\stop-relay.ps1`. A second copy on the same port exits at once instead of sharing it.

For tests, a second instance: set `RELAY_PORT`, `RELAY_CONFIG` and `RELAY_LOG`. Such an instance (any one with `RELAY_PORT` or `RELAY_CONFIG` set) uses a silent fake audio sink, no microphone, no typing into Claude, no global hotkeys, no Claude processes and an empty sessions folder (`RELAY_CLAUDE_DIR`), and it refuses port 47811. `RELAY_REAL_AUDIO=1` restores real audio only. Run `pytest` from the repo: nothing it does can be heard.

## Relay v1 (preview)

v1 is a rewrite in `src/relayvox`. It needs Python 3.11 or newer. It uses single-key push-to-talk instead of chords, asks a numbered question when the target is unclear, answers status questions out loud, and can listen for a wake word. Run it from a fresh clone, or in the same folder as v0 (but not both at once).

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e .
relayvox models              # download the Kokoro voice and the speech models now
relayvox install-hooks --dry-run   # show what would change in settings.json
relayvox install-hooks       # apply it, with a timestamped backup
relayvox doctor              # one ok / warn / fail line per check
relayvox run
```

`install-hooks` also removes v0's hook entries, so the two versions do not both fire. `relayvox uninstall-hooks` removes v1's.

### Everyday use (v1)

| Key | Windows / Linux | macOS | What it does |
|---|---|---|---|
| Talk | Right Ctrl | Right Option | Hold, speak, release. Double-tap to keep the mic open, tap again to send. |
| Dictate | Right Alt | Right Command | Hold, speak, release. Types into the focused app and sends nothing. |
| Stop | Ctrl+Alt+X | Ctrl+Alt+X | Stops speech and clears the queue. Also cancels a send before it goes out. |

A quick tap of the talk key also stops speech or cancels a send. Esc discards a recording. All keys are configurable under `[keys]` (`keys.talk`, `keys.dictate`, `keys.stop`, `keys.mouse` for a mouse side button). Set one to `""` to turn it off. If your keyboard has no Right Ctrl, `f13` to `f24` and `pause` work, and `relayvox doctor --keys` checks that your keys are being seen.

What you can say:

| Say | What happens |
|---|---|
| "Tell payments fix to commit it" / "number two, ship it" | Sent to that session. |
| "Talk to docs site" / "detach" | Everything goes there until you detach. |
| "Status" / "what's everyone doing?" | A spoken summary. Sessions that need you come first. Answered locally, nothing is sent. |
| "What did payments fix say?" / "recap docs site" | Reads that session's latest report. |
| "Repeat that" | Replays the last thing Relay said. |
| "Call number two docs" | Names session 2 "docs" for good, so "tell docs ..." goes straight there. |
| "Be quiet" / "mute" | Stops speech / mutes. |

You can ask the same questions from a terminal with `relayvox ask "status"`.

### Commands

| Command | What it does |
|---|---|
| `relayvox run` / `stop` | Start Relay (one instance at a time) or stop it. `relayvox-bg` is the same program without a console window. |
| `status` | Sessions, mic, voice and mute state. |
| `doctor [--keys]` | Checks the setup. `--keys` is a live key test. |
| `models [--wake]` | Downloads the voice and speech models now. `--wake` adds the wake-word models. |
| `voices` | Lists the voices of the current voice engine. |
| `mics` | Lists capture devices. |
| `say TEXT` | Plays text with the current voice. |
| `mute [on\|off]` | Mutes or unmutes. |
| `alias N NAME` | Names session N. |
| `ask TEXT` | Asks Relay a read-only question as if spoken. |
| `install-hooks` / `uninstall-hooks` | Adds or removes the Claude Code hooks. `--dry-run` shows the diff first. |
| `config` | Writes a commented `config.toml` if missing and prints its path. |
| `ptt down\|up\|toggle` | Push-to-talk from outside, for compositor key binds on Wayland. |

### Wake word (off by default)

Turn it on with `[wake] enabled = true`. The default phrase is "hey jarvis" (openWakeWord). There is no pretrained "Relay" or "Claude" model, but you can train your own and set `wake.model` to its `.onnx` path. The pretrained wake-word models are licensed CC BY-NC-SA 4.0, so Relay does not bundle them. `relayvox models --wake` downloads them only when you ask.

With the wake word on, the microphone is open all the time (macOS shows its mic indicator), and audio is processed on your machine only. Relay ends your message after a pause (`listen.end_silence_ms`, 1000 by default). If you pause a lot while thinking, set `listen.end = "word"` and finish with "send it" or "over". Say "cancel" or "never mind" to discard. The push-to-talk keys keep working alongside it.

### Status questions and the brain (off by default)

"Status", "recap" and "repeat" are answered from local data with no model. The optional brain (`[brain] enabled = true`) handles open questions such as "what are you all stuck on?" by calling the `claude` CLI with your existing Claude Code login. It can suggest an action, but nothing is sent to a session until you say "yes".

## How routing works

Relay sends a message only when exactly one session clearly matches. Otherwise it asks.

It matches on identity, in this order: a number ("two"), a recency phrase ("the last one", "the one that needs me"), an alias, the session title, then the project folder name. What a session recently said is only a hint, never enough to send on its own. A session that talks about a topic is often not the one working on it, so Relay does not score by content.

With no target ("ship it"), the message goes to the session you attached with "talk to", then the one you last sent to, then the only live session. If none of those applies, Relay asks.

When it asks ("Which one: 1, infra, or 3, docs site?"), it holds your words for 60 seconds. Answer with a number or a name. "Neither", a wrong answer or silence drops the message and Relay says "Not sent."

Before every send there is a short cancel window (`routing.cancel_sec`, 0.6 s by default). Tap the talk key, press Esc, or say the cancel word to stop it.

Known gap: the Claude desktop app does not say which session is on screen, so v1 cannot send to "the one in front". v0 can.

## Privacy and safety

- **Local first.** Speech recognition (Whisper) and the default voice (Kokoro `bm_george`) run on your machine. The only network use is the one-time model download, plus any cloud voice (`edge`, `elevenlabs`) you choose to switch on. There is no telemetry.
- **It only listens when you tell it to.** The microphone opens while you hold the talk key, or after the wake word if you turned that on. Voice mode keeps it open until you switch it off, so it is off at every start and needs `voice_mode.enabled`. In voice mode a detector on your PC listens for speech, only those sentences (plus 0.3 s before the first word) go to Whisper on your PC, and nothing is recorded to disk.
- **The fast brain is the one thing that leaves your PC, and only if you turn it on.** With `fast_brain: "vertex"`, your question and the session names, their status and the last lines they spoke (secrets-looking strings removed, capped) go to the Vertex project you configured. Your gcloud token is never logged or sent anywhere else. With `"haiku"` the same text goes to the Claude CLI you already use.
- **Suggestions are never sent without your yes.** The fast brain has no way to type into a session; at most it proposes a message, which is read back and sent only after a spoken "yes".
- **Nothing on the network can type into a session.** Hooks send events to Relay on `127.0.0.1` with a per-run token. The message types are `event`, `say`, `status`, `ptt`, `mute` and `stop`. None delivers text. The hook gives up after about half a second, so it cannot slow Claude Code down.
- **Session text is data.** What a session says is spoken or summarized, never acted on. In v1 the brain has no tools, and its suggestions need your spoken "yes".
- **Logs are plain.** By default they record event types, session names and timings, not what you or the sessions said (`log.transcripts = false`).
- Hook installers edit `settings.json` only after making a backup, and never touch hooks that are not theirs.

## Config (v1)

Spoken sentences are separated by `speech.sentence_pause_ms` (default 280) of silence.

`relayvox config` writes a commented `config.toml` and prints where it is. Change only what you need. Any setting can also be set from the environment as `RELAYVOX_<SECTION>_<KEY>`, for example `RELAYVOX_TTS_VOICE=bm_lewis`. Unknown keys produce a warning naming the closest match.

```toml
[tts]
voice = "bm_george"

[audio]
mic = "part of your microphone's name"

[keys]
talk = "f8"
stop = "ctrl+alt+x"
```

| Section | Key settings (default) |
|---|---|
| `[keys]` | `talk` and `dictate` (`"auto"`, the OS defaults above), `stop` (`ctrl+alt+x`), `mouse` (off), `latch_auto_end` (false). |
| `[speech]` | `max_sentences` (2), `max_chars` (240), `volume` (0.6), `speak_when_claude_focused` (true). |
| `[tts]` | `engine` (`kokoro`; also `elevenlabs`, `edge`, `system`), `voice` (`bm_george`), `voice_fr` (`ff_siwis`), `speed` (1.0), `model_dir`. |
| `[audio]` | `mic` (system default), `max_gain` (20). |
| `[stt]` | `model` (`auto`), `language` (detect), `vocabulary` (words Whisper should expect). |
| `[wake]` | `enabled` (false), `model` (`hey_jarvis`), `threshold` (0.5). |
| `[listen]` | `end` (`silence`), `end_silence_ms` (1000), `end_words`, `cancel_words`. |
| `[routing]` | `cancel_sec` (0.6). |
| `[brain]` | `enabled` (false), `model` (`haiku`). |
| `[log]` | `transcripts` (false). |

Cloud voices are opt-in. Persian and other languages without a local voice are spoken in English unless you set `tts.persian = "edge"` (needs `pip install -e ".[edge]"`). ElevenLabs reads its key from `ELEVENLABS_API_KEY` in the environment or a `.env` in the config folder.

On an NVIDIA GPU, `pip install -e ".[cuda]"` adds the CUDA libraries Whisper needs on Windows and Linux.

## How it works

1. Claude Code hooks (`Stop`, `Notification`, and the session's wrap-up report) call a tiny script. It forwards the event to Relay on `127.0.0.1` and gives up quickly if Relay is not running.
2. Relay picks one line to say: the session's own summary and question when there is one, otherwise the start of its last message, without code, links or file paths. Updates are queued so they never talk over you.
3. When you talk, Whisper turns your voice into text on your machine. Relay works out the target, opens that session through the desktop app's `claude://` link, types your words and presses Enter, then restores your clipboard and window. (v1 has a tmux path for sessions that run in a terminal.)

Design notes for v1 are in [DESIGN.md](DESIGN.md).

## Platform status

| Platform | v0 | v1 |
|---|---|---|
| Windows | Tested, daily use | Tested in CI. Not yet run end to end on hardware. |
| macOS | Not supported | Tested in CI. Untested on hardware. Needs Input Monitoring and Accessibility permissions. |
| Linux (X11) | Not supported | Tested in CI. Untested on hardware. |
| Linux (Wayland) | Not supported | Tested in CI. Untested on hardware. Bind keys in your compositor to `relayvox ptt`. |

## Uninstall

v0:

```powershell
.\stop-relay.ps1
.\.venv\Scripts\python install_hooks.py --remove
```

v1:

```bash
relayvox stop
relayvox uninstall-hooks
pip uninstall relayvox
```

Then delete the folder. Models and config live in your user data and config folders (`relayvox config` prints the config path).

Relay is an unofficial tool. It relies on how the Claude desktop app behaves today, so an app update may break delivery until Relay catches up. Questions or reports: open an issue, or write to info@delam.ai.

## License

MIT
