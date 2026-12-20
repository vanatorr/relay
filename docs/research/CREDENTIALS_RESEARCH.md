# Credentials research: "grokbot" and how to handle passwords and provider logins

Date: 2026-12-20. Scope: web research only. No code was changed.

## 1. Which project is meant

- **No official open-source "GrokBot" from xAI was found.** Search results list only community clones and lookalikes, such as `nickvasilescu/grokbot-clone` (MIT, not affiliated with xAI, listed at [trendshift](https://trendshift.io/repositories/348623)) and [Rakazo](https://github.com/elie222/rakazo). Directory listings: [openalternative](https://openalternative.co/alternatives/grok-bot). Unconfirmed: the star counts and licenses on these listings conflict between sources.
- **OpenClaw (formerly Clawdbot, then Moltbot)** is a real, open-source, self-hosted personal agent. It connects to chat apps and many accounts. MIT license, per the [README](https://github.com/openclaw/openclaw). Its earlier names are confirmed by [Palo Alto Networks](https://www.paloaltonetworks.com/blog/ai-security/why-moltbot-may-signal-ai-crisis/) and [The Register](https://www.theregister.com/2026/01/27/clawdbot_moltbot_security_concerns).
- **Most likely meant: OpenClaw.** "Grokbot" sounds like "Clawdbot" when spoken, and OpenClaw is the mature project that handles many account connections and credentials. Treat this as an inference, not a confirmed fact.

## 2. OpenClaw: how it handles credentials (official docs unless marked)

**Provider logins and API keys**
- Model auth profiles live in a per-agent SQLite database, `agents/<agentId>/agent/openclaw-agent.sqlite`. Legacy `auth-profiles.json` is now only a migration source. Source: [secrets-and-storage](https://docs.openclaw.ai/gateway/security/secrets-and-storage).
- Legacy OAuth import is `~/.openclaw/credentials/oauth.json`. Static `api_key` entries in legacy `auth.json` are scrubbed when found. Source: same page.
- SecretRefs (env, file, exec, store) are opt-in per credential. An OAuth-mode auth profile combined with a SecretRef fails activation. Source: [secrets-and-storage](https://docs.openclaw.ai/gateway/security/secrets-and-storage), [configuration](https://docs.openclaw.ai/gateway/configuration).
- The docs cover where OAuth tokens are stored, not the subscription login flow itself. UNCONFIRMED: how the Claude or ChatGPT subscription login works in detail.

**Third-party account connections (OAuth, tokens, refresh)**
- MCP OAuth access and refresh tokens are stored in `~/.openclaw/state/openclaw.sqlite`, table `mcp_oauth_stores`. Source: [secrets-and-storage](https://docs.openclaw.ai/gateway/security/secrets-and-storage).
- WhatsApp session credentials are in `~/.openclaw/credentials/whatsapp/<accountId>/creds.json`. Source: same page.
- UNCONFIRMED: refresh-token rotation policy. The docs we read do not describe it.

**Where secrets are stored**
- Config is `~/.openclaw/openclaw.json` (JSON5). Source: [configuration](https://docs.openclaw.ai/gateway/configuration).
- Stored credentials are plain files and SQLite databases. The docs do not mention encryption at rest or a keychain. Their only encryption advice is full-disk encryption on the host. Source: [secrets-and-storage](https://docs.openclaw.ai/gateway/security/secrets-and-storage).
- Hardening guidance: `~/.openclaw` at mode 700, `openclaw.json` at 600. `openclaw doctor` can warn and tighten them. Source: same page.
- On Windows, secure credential reads depend on a native helper. Native mode is auto on Windows and off by default on macOS/Linux. Source: same page.

**Gateway and UI authentication**
- Token auth: `gateway.auth.mode: "token"` with a long random `gateway.auth.token`. The CLI can read `OPENCLAW_GATEWAY_TOKEN`. Keep `gateway.bind` on loopback. Source: [exposure runbook](https://docs.openclaw.ai/gateway/security/exposure-runbook).
- Password setup is not documented in detail. Control UI is at `http://127.0.0.1:18789`. Source: [configuration](https://docs.openclaw.ai/gateway/configuration).
- Reverse proxy: use `trusted-proxy` auth with `gateway.trustedProxies` limited to the proxy IP, and block direct access to the gateway port. Source: [exposure runbook](https://docs.openclaw.ai/gateway/security/exposure-runbook).

**Multi-device pairing**
- Unknown DM senders get a pairing code. Approve with `openclaw pairing approve <channel> <code>`. Source: [README](https://github.com/openclaw/openclaw).
- Review or revoke devices with `openclaw devices list` and `openclaw devices remove <deviceId>`. Source: [exposure runbook](https://docs.openclaw.ai/gateway/security/exposure-runbook).
- The docs state pairing is "not a host-level security boundary." Source: same page.

**Secret redaction**
- File logs store raw records at mode 0600. Log tails, console output, and support bundles mask secrets. Source: [secrets-and-storage](https://docs.openclaw.ai/gateway/security/secrets-and-storage).
- Session transcripts, tool arguments, tool results, and `.env` reads keep credentials unredacted. Redaction does not apply to model context. Source: same page.
- Custom patterns: `logging.redactPatterns`. Source: same page.
- An agent can bypass API-level redaction by reading files with file or shell tools. Source: same page (quoted in search summary).

**Sandboxing of tools**
- Docker is the default sandbox backend. Podman, SSH, OpenShell, and Crabbox are also supported. Only tool execution moves into the sandbox. Sandboxing is off by default. Source: [sandboxing](https://docs.openclaw.ai/gateway/sandboxing).
- Sandboxed runs exclude the GitHub identity by default. Opting in mounts the profile read-only, which exposes credentials to code in the sandbox. Source: same page.
- `tools.elevated` runs exec outside the sandbox, on the gateway. Tool deny policy disables exec fully. Source: same page.

**Trust model**
- "OpenClaw is not a hostile multi-tenant security boundary." Anyone who can message the bot shares its tool authority. Sources: [security](https://docs.openclaw.ai/gateway/security), [exposure runbook](https://docs.openclaw.ai/gateway/security/exposure-runbook).

## 3. Security incidents and criticism (third-party reporting)

- **Unauthenticated exposure:** Kaspersky reports nearly 1,000 public installs with no auth, found via Shodan. Source: [Kaspersky](https://www.kaspersky.com/blog/openclaw-vulnerabilities-exposed/55263/). Unconfirmed: a DEV post claims 42,000+ exposed instances. Not verified.
- **Localhost trust bypass:** the agent trusts 127.0.0.1 by default. A misconfigured reverse proxy makes external requests look local. Source: [Kaspersky](https://www.kaspersky.com/blog/openclaw-vulnerabilities-exposed/55263/).
- **Plaintext secrets:** OX Security reported credentials, API keys, and env vars unencrypted in `~/.clawdbot`, and deleted secrets persisting. Source: [OX Security](https://www.ox.security/blog/one-step-away-from-a-massive-data-breach-what-we-found-inside-moltbot/). GitGuardian listed the files holding gateway tokens and provider keys. Source: [GitGuardian](https://blog.gitguardian.com/moltbot-personal-assistant-goes-viral-and-so-do-your-secrets).
- **Prompt injection:** malicious email content led the agent to leak a key, send emails, and dump the home directory. Reported, not verified. Source: [Kaspersky](https://www.kaspersky.com/blog/openclaw-vulnerabilities-exposed/55263/).
- **Malicious skills:** Kaspersky reports 230+ malicious skills on ClawHub and GitHub, including a stealer. Source: same. Tenable reported fake VS Code extensions. Source: [Tenable](https://tenable.com/blog/agentic-ai-security-how-to-mitigate-clawdbot-moltbot-openclaw-vulnerabilities).
- **Audit count:** Kaspersky cites an audit finding 512 vulnerabilities, 8 critical, with no CVE IDs. Unconfirmed: CVE numbers.

## 4. What we copy, what we do better

Our app: Windows-first Tauri 2 control room, Rust core, Python speech daemon, local IPC on port 47811 with no auth today.

Copy from OpenClaw (the parts that work):
- Token-gated gateway, loopback-only bind by default, and `security audit`-style self-check. Source: [exposure runbook](https://docs.openclaw.ai/gateway/security/exposure-runbook).
- Pairing codes and a device list with revoke. Source: same page.
- Secret references (env, file, store) so config never holds raw keys. Source: [configuration](https://docs.openclaw.ai/gateway/configuration).
- Log redaction plus a secret scanner in CI. Source: [secrets-and-storage](https://docs.openclaw.ai/gateway/security/secrets-and-storage).

Do better (where OpenClaw is weak):
1. **Keychain, not files.** OpenClaw stores credentials in plain SQLite and JSON. We use Windows Credential Manager (DPAPI-protected) through the Rust core. macOS Keychain later. UNCONFIRMED: exact Credential Manager API details; verify in the `windows` crate docs before coding.
2. **Provider sign-in stays in each provider's own CLI or OAuth flow.** We never read or copy the Claude or ChatGPT subscription tokens. We store only a handle or status. Reason: OpenClaw's model-auth tokens sit in the agent's readable store.
3. **Authenticated IPC.** Replace unauthenticated port 47811 with a per-install random token, or a Windows named pipe with a current-user-only ACL. Do not trust 127.0.0.1 alone. Reason: Kaspersky's localhost bypass.
4. **Secrets never in model context or transcripts.** Filter tool args and results before they reach the model or the transcript store. OpenClaw keeps them raw. Source of the gap: [secrets-and-storage](https://docs.openclaw.ai/gateway/security/secrets-and-storage).
5. **Scoped, short-lived tokens** for each agent task. Revoke on task end.
6. **Encrypted local DB** for session state (SQLCipher or DPAPI-wrapped key). UNCONFIRMED: final choice; not sourced.
7. **Phone and remote access by pairing only.** No open port. Use an identity-aware proxy if exposed, per the [exposure runbook](https://docs.openclaw.ai/gateway/security/exposure-runbook).
8. **Kill switch and revoke-all** that stops every agent and deletes all device tokens in one action.
9. **Sandbox on by default** for tool execution. Deny exec unless approved. Source of the gap: [sandboxing](https://docs.openclaw.ai/gateway/sandboxing) (off by default).
10. **No marketplace of unreviewed skills** without signing and review. Source: [Kaspersky](https://www.kaspersky.com/blog/openclaw-vulnerabilities-exposed/55263/).

## 5. Open items

- Confirm OpenClaw's subscription OAuth flow and token refresh behavior (not in the pages read).
- Confirm the exact Windows Credential Manager and DPAPI APIs before implementation.
- Verify the 42,000 exposed-instance figure before quoting it publicly. Not verified.

## Owner decision (2026-12-20): copy the Grok Bot Vault model
Reference: xAI's Grok Bot Vault docs (https://docs.x.ai/grok-bot/vault, https://docs.x.ai/grok-bot/approvals-security-and-privacy).
- **Vault**: logins, cards and API keys are saved once; the assistant uses them without ever seeing the value.
- **Lookup order**: our Vault (Windows Credential Manager, DPAPI) -> a connected password manager (e.g. 1Password CLI, optional) -> a **Secure Form**.
- **Secure Form**: when a secret is needed, the app opens its own native window on screen (not the chat, not anything the model writes); the value is masked, goes straight into the Vault, is excluded from transcripts and logs, and is never shown to the model or shown again.
- **What agents get**: only a handle (e.g. `vault://github/token`). The value is injected at execution time (environment variable or fill), and any echo of it in tool output is redacted before the model or the transcript sees it.
- **Never**: secrets typed in chat, secrets in prompts, secrets in plain files. Single sign-on, passkeys and QR logins are done by the owner in the provider's own window.

## Same pattern elsewhere (owner pointed to Hark Pro "and these guys", 2026-12-20)
- **Hark Pro** (privacy-focused personal assistant): reviews describe an in-house encrypted vault, "Secured by Hark", for passwords and payment details; one low-authority listing claims end-to-end encryption. No official security whitepaper or audit found. Sources: https://techcrunch.com/2026/10/06/hark-releases-an-ai-personal-assistant-with-a-focus-on-privacy/ , https://www.layer3labs.io/guides/hark-pro-explained , https://www.secnews.gr/en/738462/hark-pro-voithos-ai-brett-adcock/
- **1Password for agents**: lets an agent (including Claude) sign in without the password being revealed to it. Sources: https://1password.com/blog/closing-the-credential-risk-gap-for-browser-use-ai-agents , https://www.techrepublic.com/article/news-1password-claude-passwordless-sign-in-ai-agents/
- **Anti-pattern (Okta test of OpenClaw)**: an agent asked for the login in a Telegram chat; OAuth with a refresh token in the OS keychain was the safer path. Source: https://www.okta.com/newsroom/articles/why-ai-guardrails-are-not-enough/
- **Our addition**: the Secure Form shows an anti-spoofing mark the owner picks at setup (image or phrase), so a fake form drawn by a model or a web page is recognisable.
