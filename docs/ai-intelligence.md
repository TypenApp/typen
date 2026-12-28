# AI: Layer 2 Local Models & Layer 3 BYOK Cloud AI

> **Features** · 6 min read  
> Hardware-aware local ONNX/GGUF sentence analysis (400ms Pause Pill & Ctrl+Shift+R hotkey) and consent-gated BYOK Cloud AI with hard USD spending limits.

## Contents

1. [The 3-Layer Intelligence Hierarchy](#three-layer-intelligence)
2. [Layer 2 Hardware Detection & Idle Unloading](#layer2-hardware-selection)
3. [Layer 3 BYOK Consent, OS Keyring & Spending Circuit Breakers](#layer3-byok-guardrails)

---

<a id="three-layer-intelligence"></a>
## The 3-Layer Intelligence Hierarchy

Typen strictly separates real-time keystroke correction from heavy neural inference so typing latency never degrades:

- Layer 1 (Always-On, < 0.4ms): Deterministic mmap Lexicon + SymSpell + Trigram Context Model + Confusion Sets.
- Layer 2 (Local AI, On-Device): a grammar model (T5-mini, ONNX, about 58 MB) built into Typen checks a sentence in about 40 ms after a >= 400ms pause at a sentence boundary (non-focus-stealing Pause Pill) or via the explicit Ctrl+Shift+R hotkey. Each of its changes is scored on its own, and only the ones it clearly prefers are kept. Narrow rules for common errors the model misses (pronoun case such as 'Me and him went' or 'between you and I', 'Who's book', 'more easier', 'enjoys to swim', 'don't have no', a missing possessive apostrophe as in 'my mums house') run in the same check. The optional accuracy boost adds a small language model on top.
- Layer 3 (BYOK Cloud AI, Explicit Invocation Only): Direct HTTPS calls to OpenAI, Anthropic, Gemini, or custom OpenAI-compatible endpoints using your own API key stored in OS Keyring.

<a id="layer2-hardware-selection"></a>
## Layer 2 Hardware Detection & Idle Unloading

LocalModelManager.detect_hardware_profile() inspects CPU cores, system RAM, and platform accelerators (DirectML on Windows, CoreML on macOS, CPU-AVX2 on Linux).

The grammar model ships inside the app, so it works from the first launch with nothing to download, and it can't be removed. The **accuracy boost** (Settings -> Intelligence -> On-device models) is an optional download of about 1.1 GB for computers with at least 8 GB of RAM: Qwen2.5 1.5B (Apache-2.0) and the matching llama.cpp runtime (MIT), both checked against fixed SHA-256 fingerprints. It runs as a private llama.cpp process on this computer only, reachable from Typen alone and closed together with it, and uses about 1.5 GB of RAM while loaded. It joins the pause check, which then takes about half a second, and its findings are only ever underlined, never applied on their own. A finding is kept only if it swaps a small grammar word, a sound-alike or another form of the same word; rewording, British-to-American spelling, dropped words and changes the grammar model strongly disagrees with are thrown away. In Typen's benchmark of 157 common errors it raises the share caught from 147 to 150, without flagging any of 342 correct sentences.

To preserve system memory, if no sentence evaluation occurs for 300 seconds (MODEL_IDLE_UNLOAD_SECONDS), the local model automatically unloads from RAM until needed again.

<a id="layer3-byok-guardrails"></a>
## Layer 3 BYOK Consent, OS Keyring & Spending Circuit Breakers

Cloud AI is never invoked during ordinary background typing. Even when explicitly invoked, BYOKProviderManager enforces four mandatory guardrails:

- 1. OS Keyring Storage: API keys are stored in Windows Credential Locker or macOS Keychain via keyring and scrubbed from all logs by SecretRedactingFilter.
- 2. Explicit Transmission Disclosure & Consent: Requires user_consented=True or global consent opt-in before a single byte leaves the machine.
- 3. Local-Only Lockdown Switch: A master circuit breaker in SpendingController that blocks all outbound AI network calls with LocalOnlyLockdownError.
- 4. Hard Daily & Monthly USD Spend Caps: UsageTracker logs token counts (never prompt text) in ai_usage.sqlite3 and halts requests once daily ($2.00 default) or monthly ($15.00 default) limits are reached.

---

*Part of the [Typen Documentation](https://github.com/TypenApp/docs) · [Read on the web](https://typen.org/docs/ai-intelligence) · [TypenApp on GitHub](https://github.com/TypenApp)*
