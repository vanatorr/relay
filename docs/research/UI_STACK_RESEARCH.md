# UI stack and architecture research (Windows first)

Date of research: 2026-12-20. Sources are linked inline. Anything marked **UNCONFIRMED** could not be verified from a primary source.

## 1. Anthropic's new language: Rattle

**Verdict:** Yes, it exists. Anthropic published it as a research preview. It is not a fit for the app's UI, audio, keychain, or updater code, now or in the near future.

Facts from the primary repo ([github.com/anthropics/rattle](https://github.com/anthropics/rattle), README read directly via WebFetch):
- What it is: a Rust-like, dependently typed language for "verified systems programming". Functions carry `requires`/`ensures` contracts, proven in AnTT, a proof assistant shipped in the same repo ([README](https://github.com/anthropics/rattle/blob/main/rattle/README.md)).
- Status, quoted: "Research preview. Not maintained and not accepting contributions." and "Rattle is not security audited, so it should not be used for deployment or verification of untrusted or malicious code." ([repo](https://github.com/anthropics/rattle)).
- Platform: "We currently only support x86-64 Linux with no glibc." ([repo](https://github.com/anthropics/rattle)). No Windows target stated.
- License: Apache-2.0 ([repo](https://github.com/anthropics/rattle)).
- Tooling: compiler, AnTT proof checker, an x86 model in Lean/AnTT, two Agent Skills files. Build is Bazel-driven; no package registry ([repo](https://github.com/anthropics/rattle)).
- Capabilities: no GUI, audio, keychain, or updater story mentioned. FFI to C is partial: C calls are allowed but their contracts are taken as axioms, and proving FFI is an open question ([repo](https://github.com/anthropics/rattle)).
- Trust gap: the README says the frontend (Rattle source to MIR) is trusted, not proved ([repo](https://github.com/anthropics/rattle)).
- Secondary coverage: release dated 17 Dec 2026 as an "Initial release" commit ([OfficeChai](https://officechai.com/ai/anthropic-releases-rattle-a-rust-like-language-built-to-prove-ai-written-code-is-correct/), [ai-tldr](https://ai-tldr.dev/releases/anthropic-rattle-language/)). Build cost reported at 4-6 hours on 12 cores, 32 GiB ([ai-tldr](https://ai-tldr.dev/releases/anthropic-rattle-language/)). I found no Anthropic blog post; the repo is the primary source.
- **UNCONFIRMED:** a claim that debug builds are 10x faster than Rust (a Digg summary). Not in the README I read.

Verdict by component:
- UI, canvas, voice, updater, keychain, IPC: **do not use**. Wrong platform, no ecosystem.
- Verified core logic (for example, the approval/policy state machine or the permission decision function): **later, as an experiment**, only once it has a Windows target or a maintained fork. Keep it in a watch list, not in the build.
- Rust remains the right core language today ([Rust](https://www.rust-lang.org/)).

## 2. Desktop UI stack

Compared options (Windows first):

| Option | Rendering | Footprint evidence | Maturity notes | Verdict |
|---|---|---|---|---|
| Tauri 2 (Rust core + system webview) | WebView2 on Windows | Idle 42 MB vs Electron 168 MB; six windows ~172 MB vs ~409 MB ([tech-insider, Jul 2026, secondary](https://tech-insider.org/tauri-vs-electron-2026/)) | Mature; security model and capability ACLs documented ([Tauri](https://v2.tauri.app/)) | **Recommended** |
| GPUI (Zed) | GPU, own renderer | Only a toy 3-way test: GPUI ~88 MB, Tauri 142 MB, Electron 150 MB at idle ([Better Stack](https://betterstack.com/community/guides/scaling-nodejs/gpui-rust-desktop-rendering/)) | Windows support shipped Oct 2025 ([Zed Windows docs](https://zed.dev/docs/windows)); docs disagree on backend (DirectX 11 vs Vulkan); GPUI moved to its own repo ([Zed](https://zed.dev/blog/gpui-own-repository)). API churn is likely but **UNCONFIRMED** | Best candidate for a later rewrite of the canvas |
| Iced | wgpu, Elm-style | No numbers found | MIT; web support experimental ([pistack](https://www.pistack.xyz/posts/2026-12-10-rust-gui-frameworks-egui-iced-slint-comparison/)) | Not now |
| Slint | Compiled markup, own renderer | No numbers found | GPL or royalty-free or commercial license ([pistack](https://www.pistack.xyz/posts/2026-12-10-rust-gui-frameworks-egui-iced-slint-comparison/)). Commercial license cost matters if it becomes a business | Viable alternative; license check needed |
| Dioxus | Webview or native | No numbers found | Maturity "evolving" in an older table ([textbook](https://book.derekmolloy.ie/textbook/edge-programming/chapter9/91-gui-intro/)); no 2026 data | Not now |
| egui | Immediate mode, wgpu | No numbers found | Apache-2.0; one write-up judged it wrong for a dense polished UI ([Medium](https://medium.com/@yalovoy/i-built-the-same-app-with-five-gui-frameworks-tauri-slint-egui-dioxus-and-flutter-for-linux-31bd6f59ff6a)) | Not now |
| Electron | Bundled Chromium | Baseline (highest) | Mature | Rejected: memory and security surface |

Accessibility: I found no comparative audit for any option. **UNCONFIRMED** for all. Tauri uses the OS webview, so it inherits the browser accessibility tree; this is a reasoned expectation, not a measured result.

Canvas performance: the decisive factor is virtualization (only draw visible cards) and throttled state updates, not the framework. A webview canvas with a library such as React Flow or a custom canvas is enough for dozens of live agent cards. **UNCONFIRMED** that it holds at hundreds of cards on Windows; measure it.

**Recommendation:** Tauri 2, Rust backend, a TypeScript frontend for the whiteboard. Keep the canvas behind one module so GPUI can replace it later without touching the rest.

## 3. Language per component

- **Core orchestrator (agent supervision, event bus, state):** Rust. Memory-safe, fast, and Tauri's native language ([Tauri](https://v2.tauri.app/)).
- **UI (whiteboard):** TypeScript inside the Tauri webview. Easiest path to a polished canvas.
- **Speech (STT, VAD, TTS):** keep the existing Python daemon for now. faster-whisper on CUDA is working. Run it as a sidecar over local IPC.
  - Later option: whisper.cpp (CPU, CUDA, Vulkan, Metal) ([Const-Me port](https://gist.github.com/geekodour/8734b3bf22b8ede61fb5bfc92ce68fe3) is a secondary source). A 2026 blog reports faster-whisper ~12x real time vs whisper.cpp CUDA ~8x on an RTX 4070 with large-v3 ([DEV](https://dev.to/jovan_chan_9500711396d4e6/faster-whisper-vs-whispercpp-vs-whisperx-2026-o29), secondary, methodology unverified). Tom's Hardware benchmarked Whisper across 18 GPUs ([Tom's Hardware](https://www.tomshardware.com/news/whisper-audio-transcription-gpus-benchmarked)).
  - sherpa-onnx: only a mobile CPU benchmark found. **UNCONFIRMED** Rust bindings and Windows GPU numbers. Do not switch without a local benchmark.
  - Decision rule: move to Rust only after a benchmark on the owner's GPU shows a clear gain.
- **Agent adapters (Claude, Codex):** Rust, calling the agents as subprocesses. See section 4.
- **Updater:** Tauri updater plugin (Rust side) with signed artifacts.
- **Proof or policy checks (later):** Rattle is a candidate only as described in section 1.

## 4. Controlling agents programmatically

**Claude Code (official):**
- Headless: `claude -p "<prompt>" --output-format stream-json --verbose --include-partial-messages` streams newline-delimited JSON events ([Claude Code headless docs](https://code.claude.com/docs/en/headless)).
- Use `--bare` for scripted calls: skips hooks, MCP auto-discovery, CLAUDE.md. Recommended for SDK-style calls ([headless docs](https://code.claude.com/docs/en/headless)).
- Permissions: `--permission-mode dontAsk|acceptEdits|auto` and `--permission-prompts none` for unattended runs. Denials show as `permission_denied` events ([headless docs](https://code.claude.com/docs/en/headless)).
- Sessions: `--resume <id>` and `--continue` ([headless docs](https://code.claude.com/docs/en/headless)).
- Subagent messages carry `parent_tool_use_id` so the UI can rebuild the agent tree ([headless docs](https://code.claude.com/docs/en/headless)). This is the key field for a whiteboard.
- Agent SDK: Python and TypeScript packages; the CLI page recommends them for full control ([Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview.md)). No Rust SDK found: **UNCONFIRMED** that none exists officially. Use the CLI from Rust.

**OpenAI Codex (official):**
- `codex exec --json` turns stdout into JSONL events: `thread.started`, `turn.started`, `turn.completed`, `turn.failed`, `item.*`, `error` ([Codex non-interactive docs](https://developers.openai.com/codex/noninteractive.md)).
- `codex exec resume` for multi-stage pipelines; `--output-schema`-style flag writes final JSON to disk ([same](https://developers.openai.com/codex/noninteractive.md)).
- `codex app-server`: JSON-RPC over stdio (newline-delimited JSON) by default; WebSocket is "experimental and unsupported". Methods: `initialize`, `thread/start|resume|fork`, `turn/start|steer|interrupt`; notifications `item/agentMessage/delta`, `item/completed`, `turn/completed` ([app-server docs](https://learn.chatgpt.com/docs/app-server)). Some methods need an `experimentalApi` capability; `plugin/*` is "under development" ([same](https://learn.chatgpt.com/docs/app-server)). The page says app-server powers rich clients such as the VS Code extension.
- Conflict: a Mintlify mirror shows method-style event names (`turn/started`) that differ from the official `turn.*` form. Check the installed version's real output before writing a parser ([search results](https://www.mintlify.com/openai/codex/concepts/non-interactive-mode)).
- Verdict: use `codex exec --json` for headless jobs (stable-looking, documented). Use app-server for live session control, pinning the Codex version and avoiding experimental methods.

**Reference products (structure only, not verified in detail):** Conductor, Codex app, Claude desktop and T3 Code all supervise multiple agent sessions. **UNCONFIRMED** internal architecture for each; I did not read their source. Treat them as product references only.

**Best practice for showing live state:**
- One normalized event stream per agent (`started`, `delta`, `tool`, `approval_needed`, `completed`, `error`) keyed by session ID and parent ID.
- Send diffs to the UI, not full transcripts. Batch updates to about 10 per second per card.
- Cards show status, last tool, and cost, not raw text, by default.

## 5. Security

- **Signed auto-update:** Tauri's updater signature is mandatory and cannot be disabled; the private key signs artifacts at build time; the public key lives in `tauri.conf.json`; HTTPS is enforced in production ([Tauri updater](https://v2.tauri.app/plugin/updater/)). The page does not describe rollback or freeze protection. **UNCONFIRMED** whether it has it; add a monotonic version check ourselves.
- **TUF:** a framework for secure update systems with explicit roles and rollback protection ([TUF spec](https://theupdateframework.io/specification)). Use as a design reference; full TUF is overkill for a single-vendor app now.
- **Windows code signing:** Trusted Signing is now called Artifact Signing and is GA ([Microsoft blog, Jan 2026](https://techcommunity.microsoft.com/blog/microsoft-security-blog/simplifying-code-signing-for-windows-apps-artifact-signing-ga/4482789)). It does not give instant SmartScreen trust; new files warn until reputation builds ([Microsoft code signing options](https://learn.microsoft.com/windows/apps/package-and-deploy/code-signing-options)). Public-trust signing is recognized by Smart App Control and SmartScreen ([Microsoft blog](https://techcommunity.microsoft.com/blog/microsoft-security-blog/simplifying-code-signing-for-windows-apps-artifact-signing-ga/4482789)).
- **Local IPC auth (per-install token, named pipes):** **UNCONFIRMED** from sources. Reasoned design: named pipe with an ACL limited to the current user, plus a random per-install token. Verify before shipping.
- **Secrets in OS keychain:** **UNCONFIRMED**. Windows Credential Manager or DPAPI is the expected store; I could not confirm docs in this session. Do not store provider tokens in plain files.
- **Sandboxing agent processes:** Claude Code's sandbox hides common credential locations by default in v2.1.341+ ([headless docs](https://code.claude.com/docs/en/headless)). Run agents with a restricted permission mode and a separate working directory.
- **Self-improvement pattern (design recommendation, not sourced):**
  1. The agent proposes a change on a git branch in an isolated worktree.
  2. Tests and a diff review run in CI, not in the running app.
  3. CI builds and signs a release.
  4. The owner approves install.
  5. The running app never executes model output as code.

## 6. Token efficiency

- Prompt caching: cache writes cost 1.25x base input (5-min TTL) or 2x (1-hour TTL); cache reads cost 0.1x, or 0.05x on Opus 5.5 and Sonnet 5.5 ([Anthropic prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)).
- Minimum cacheable prompt: 512 tokens for Haiku 5.5, Sonnet 5.5, Opus 5.5 ([same](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)). Shorter prompts are silently not cached.
- Put the cache breakpoint on the last block that stays identical across requests (system prompt and tool definitions), not on the changing user message ([same](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)).
- Fast-model-first routing: send triage, state summaries and routing to the cheapest fast model; escalate only for hard work. Design recommendation, pricing not verified here.
- Compact state: pass each agent a short summary and the last N events, not the full transcript.
- Event diffs: the UI and the orchestrator consume deltas (section 4).

## 7. Future-proofing for a possible business

Design now, build later. Minimal changes, no overbuilding:
- **Accounts:** use an external identity provider (OIDC/OAuth sign-in via a provider). The app never sees or stores user passwords. Keep a user ID field in local config so it can be linked later.
- **Server/sync:** keep the core as a library so a sync server can reuse it later. No server code now.
- **Licensing and telemetry:** telemetry off by default and opt-in only. Store a license key slot in config, unused for now.
- **Code signing identity:** one publisher name and one signing certificate, managed outside the repo. Artifact Signing needs an identity from the start (section 5).
- **Update channels:** `stable` and `beta` as a field in the update manifest from day one, even if only `stable` is published.
- **Platforms:** Windows first. Keep OS calls (keychain, IPC, paths) behind a thin trait so macOS and Linux are additions, not rewrites.

## 8. Recommendation summary

1. Build the app in Tauri 2 with a Rust core and a TypeScript whiteboard UI.
2. Do not use Rattle now. Revisit only when it has a Windows target or a maintained fork.
3. Keep the Python speech daemon; benchmark whisper.cpp on the owner's GPU before moving.
4. Drive Claude with `claude -p --output-format stream-json` and Codex with `codex exec --json`; use Codex app-server only for live control, with a pinned version.
5. Normalize all agent output into one event stream keyed by session and parent ID; send deltas to the UI.
6. Sign updates with Tauri's updater; buy Artifact Signing early for SmartScreen reputation.
7. Store secrets in the OS keychain (verify the API before building).
8. Run agents with restricted permissions; the app never executes model output.
9. Self-improvement goes through a git branch, CI tests, a signed build, and owner approval.
10. Future-proof now: identity provider, opt-in telemetry, update channels, platform trait. No server or accounts built yet.

## Unconfirmed list

- Rattle "10x faster debug builds" claim.
- Iced, Dioxus, egui accessibility and performance numbers.
- GPUI Windows backend and API stability.
- Rust bindings and Windows GPU benchmarks for sherpa-onnx and whisper.cpp.
- Windows keychain and named-pipe API details.
- Whether Tauri's updater includes rollback protection.
- Whether an official Claude Agent SDK for Rust exists.
- Codex app-server event naming for the installed version.
