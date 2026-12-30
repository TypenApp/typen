export interface DocSection {
  heading: string;
  id: string;
  paragraphs: string[];
  codeBlock?: {
    language: string;
    title: string;
    code: string;
  };
  bullets?: string[];
}

export interface DocArticle {
  slug: string;
  title: string;
  shortTitle: string;
  category: string;
  summary: string;
  readingTime: string;
  sections: DocSection[];
}

export const DOC_ARTICLES: DocArticle[] = [
  {
    slug: "getting-started",
    title: "Getting Started & Cross-Platform Installation",
    shortTitle: "Getting Started",
    category: "Foundation",
    summary:
      "Install Typen on Windows (stable), macOS (alpha) or Linux (public beta), understand the tray service and Settings window, grant the OS permissions each platform needs, and check that corrections are live.",
    readingTime: "5 min read",
    sections: [
      {
        id: "architecture-overview",
        heading: "How Typen Works",
        paragraphs: [
          "Typen is engineered around a strict two-process separation: a lightweight, always-on background service that hooks system-wide keyboard input with sub-millisecond word evaluation latency, and an on-demand 10-screen Settings window. Both run from the same executable (typen.exe); the Settings window is started with the --settings flag. The Qt Quick/QML front end (PySide6-Essentials) is used when installed; the current builds ship the lightweight native fallback window.",
          "When you close the Settings window, the UI process terminates completely (0% UI CPU and 0 MB GUI RAM), while the background daemon continues correcting typos across every native and web application on your machine.",
        ],
        bullets: [
          "100% Offline Core: Zero cloud dependency for everyday spelling, grammar, homophone, and punctuation corrections.",
          "464,000+-Word Memory-Mapped V2 Lexicon: Instant cold startup (< 150ms) via zero-copy mmap binary tables.",
          "Free and open source: every feature is available to everyone; there is no trial, licence key or account.",
        ],
      },
      {
        id: "windows-setup",
        heading: "Windows 10 & 11 Installation",
        paragraphs: [
          "Windows is the stable platform: the build has been verified end to end on real machines. Download the installer (.exe) or portable (.zip) build from the Download page — every file is attached to the matching GitHub release — and compare its SHA-256 with the value shown there. The Windows build is not code-signed yet, so SmartScreen will show a warning on first run: choose More info, then Run anyway.",
          "The installer offers launch-at-login and creates Start menu shortcuts for the service and for Settings. After launch the Typen mark (a black tile with \"Aa_\" and a red squiggle; white on dark taskbars, grey while paused) appears in the system tray, and on the very first run the Settings window opens so you can see the service is live. The keyboard hook is only attached once the tray icon is on screen, so Pause and Quit are always reachable. Right-click the icon to pause, open Settings, or quit; launching the Start-menu entry again while the service is running opens Settings instead of a second copy. The portable build is a one-folder PyInstaller bundle: unzip it anywhere and run typen.exe.",
          "On Windows, Typen uses SetWindowsHookExW (WH_KEYBOARD_LL) to observe keys and Raw Input (WM_INPUT) to notice mouse clicks, paired with atomic SendInput (KEYEVENTF_UNICODE) packets tagged with TYPEN_EXTRA_INFO_TAG so synthetic keystrokes are never re-evaluated. The hook callback does nothing but queue the event and return, so Typen can never hold up the system input chain; all correction work runs on a separate worker thread, and if that worker ever falls behind, the hook releases itself and the tray reports 'Not correcting' rather than slowing your machine down.",
        ],
        codeBlock: {
          language: "powershell",
          title: "Verify and launch from PowerShell",
          code: `# 1. Verify the download
Get-FileHash .\\Typen-<version>-win64-setup.exe -Algorithm SHA256
# ...and compare with SHA256SUMS.txt on the GitHub release

# 2. Start the background service (tray icon)
& "$env:LOCALAPPDATA\\Programs\\Typen\\typen.exe"

# 3. Open the Settings window (connects to the service over a Named Pipe)
& "$env:LOCALAPPDATA\\Programs\\Typen\\typen.exe" --settings

# Optional: print a one-line health check and exit
& "...\\typen.exe" --headless-check`,
        },
      },
      {
        id: "macos-setup",
        heading: "macOS 12+ Setup (Input Monitoring & Accessibility) — Alpha",
        paragraphs: [
          "The macOS build is in alpha: it is built and packaged by the release pipeline but has not yet been tested on a real Mac, so expect rough edges and please report what you find. Check the Downloads page for availability: the macOS build is listed there only once it has been published. Open the .dmg and drag Typen to /Applications. Because Typen listens to keystrokes through a Quartz Event Tap (CGEventTapCreate) and types corrections with CGEventPost, macOS requires two permissions: Input Monitoring (to read keys) and Accessibility (to inject replacements).",
          "On first launch macOS shows both prompts. Approve them in System Settings -> Privacy & Security -> Input Monitoring and -> Accessibility, then relaunch. If a permission is missing, the menu-bar status reads 'Not correcting' with the exact step to fix it; the service keeps running so Settings remains available.",
          "Every focus change checks IsSecureEventInputEnabled() and the focused element's AXSecureTextField role, so password prompts and Secure Keyboard Entry terminals are never read. Launch at login is a per-user LaunchAgent (~/Library/LaunchAgents/io.typen.desktop.plist) that is loaded with launchctl immediately. Data lives in ~/Library/Application Support/Typen.",
        ],
      },
      {
        id: "linux-setup",
        heading: "Linux Setup (X11 & Wayland via IBus) — Beta",
        paragraphs: [
          "The Linux build is in public beta: feature-complete, but not yet tested on a real Linux machine, so please report what you find. Check the Downloads page for availability: Linux artifacts (.deb, AppImage, portable tar.gz) are listed there only once they have been published, each with a minisign signature. Data lives in $XDG_DATA_HOME/typen (default ~/.local/share/typen) and launch at login uses an XDG autostart entry.",
          "X11 sessions: the service uses the XRecord extension to observe keys and XTest to type corrections; window class and title (EWMH _NET_ACTIVE_WINDOW / WM_CLASS) identify password managers, polkit and keyring prompts, and terminals. Because XRecord observes keys after delivery, the delimiter you typed is deleted and re-typed together with the corrected word.",
          "Wayland sessions: compositors do not allow global key hooks, so the service reports 'Not correcting' and asks you to enable the IBus engine. Install ibus, python3-gi and gir1.2-ibus-1.0 (the .deb recommends them), then add 'English (Typen)' under Settings -> Keyboard -> Input Sources and switch to it. The engine receives IBUS_INPUT_PURPOSE_PASSWORD / PIN and the NO_SPELLCHECK hint from applications, so secure fields are never touched, and replaces text with delete_surrounding_text + commit_text.",
        ],
      },
      {
        id: "kill-switch",
        heading: "Pausing and the Esc Kill Switch",
        paragraphs: [
          "There are three ways to stop Typen from touching your keyboard, from gentlest to strongest:",
        ],
        bullets: [
          "Pause hotkey — Ctrl+Alt+P (changeable under Settings -> General). Toggles pause from any application; the tray icon turns grey while paused. Ctrl+Alt+, opens Settings.",
          "Esc switch — hold Esc for 10 seconds. If anything ever feels wrong, hold the Escape key down for 10 seconds (adjustable between 5 and 60 seconds in Settings -> General, or switch it off there). Typen pauses and shows a notification; hold Esc again for 10 seconds to resume, or use the tray menu or the Settings window. The switch is watched independently of the keyboard hook, so it works even if the hook itself is the problem. It is available on Windows, macOS and X11 (not on Wayland, where Typen never holds a global hook).",
          "Quit from the tray menu, or --stop from a terminal (see below).",
        ],
      },
      {
        id: "safe-mode",
        heading: "Safe Mode",
        paragraphs: [
          "Once the kill switch has fired, Typen stays in safe mode across restarts: the service and tray still start, Settings still works, but no keyboard hook is attached and the status reads 'Not correcting — Typing assistance was switched off by the emergency stop (Esc held)'. To go live again, choose 'Resume typing assistance' in the tray menu, press the pause hotkey, click Resume in Settings, or start the service with --resume. You can also enter safe mode deliberately with --safe-mode.",
        ],
      },
      {
        id: "logs-and-flags",
        heading: "Logs and Command-Line Flags",
        paragraphs: [
          "Typen writes a rotating log (1 MB x 5 files) to <data dir>/logs/typen.log; the service's data directory is %USERPROFILE%\\.typen_desktop on Windows, ~/Library/Application Support/Typen on macOS and ~/.local/share/typen on Linux. The log records hook installation, hotkey registration, health degradations and any unhandled exception, so it is the first thing to attach to a bug report. Set TYPEN_LOG_LEVEL=DEBUG for more detail.",
          "The same flags work with python -m typen.launcher when running from source, and --data-dir <path> points any of them at an alternative data directory.",
        ],
        codeBlock: {
          language: "powershell",
          title: "Service control flags",
          code: `# Open Settings (starts the service first if it is not running)
& "...\\typen.exe" --settings

# Ask a running service to shut down cleanly (falls back to terminating it)
& "...\\typen.exe" --stop

# Start without attaching the keyboard hook (tray + Settings only)
& "...\\typen.exe" --safe-mode

# Clear safe mode and start correcting again
& "...\\typen.exe" --resume

# One-line health check (hook state, data dir), then exit
& "...\\typen.exe" --headless-check`,
        },
      },
    ],
  },
  {
    slug: "core-engine",
    title: "Core Typing Engine, Suffix-Diff Replacement & Undo Mechanics",
    shortTitle: "Core Engine & Undo",
    category: "Core Architecture",
    summary:
      "Deep dive into InputSessionManager, SuffixDiffPlanner, retroactive two-word homophone repair, sentence capitalisation, and deliberate double-Backspace undo.",
    readingTime: "6 min read",
    sections: [
      {
        id: "word-boundary-evaluation",
        heading: "Word Boundary Evaluation & Caret Invalidation",
        paragraphs: [
          "Unlike intrusive browser extensions that parse entire DOM trees on every keystroke, InputSessionManager maintains a tiny ephemeral ActiveWordBuffer and a 5-token ContextRingBuffer.",
          "Whenever you click the mouse, press an arrow/navigation key (Left, Right, Home, End), or use any Ctrl/Alt/Cmd shortcut, the word buffer immediately transitions to BufferState.TAINTED. A tainted buffer never backspaces or mutates surrounding text until a clean word boundary restarts.",
        ],
      },
      {
        id: "suffix-diff-planner",
        heading: "Flicker-Free Suffix-Diff Replacement (SuffixDiffPlanner)",
        paragraphs: [
          "When replacing a misspelled token such as 'recieved ' with 'received ', SuffixDiffPlanner computes the longest common prefix ('rec', length 3) and only backspaces the diverging suffix ('ieved', 5 backspaces) before injecting 'eived ' in a single atomic OS input packet.",
          "This eliminates visual caret jitter and prevents race conditions in fast electron, terminal, or rich-text editors.",
        ],
        codeBlock: {
          language: "python",
          title: "SuffixDiffPlanner Example (src/typen/input/diff_planner.py)",
          code: `plan = SuffixDiffPlanner.plan(
    original_full="recieved ",
    target_full="received ",
    delimiter_was_suppressed=True,
)
# plan.common_prefix_len == 3 ("rec")
# plan.backspaces_to_send == 5 ("ieved")
# plan.text_to_inject == "eived "`,
        },
      },
      {
        id: "retroactive-homophones-and-grammar",
        heading: "Retroactive Two-Word Homophone & Subject-Verb Repair",
        paragraphs: [
          "Some confusions cannot be resolved until the following word is completed. When you type 'your ' followed by 'welcome ', the engine evaluates the two-word bigram at the second word boundary and atomically transforms 'your welcome ' into 'you're welcome ' (preserving initial capitalisation).",
          "Contextual grammar also repairs subject-verb agreement and plural determiners in real time: 'Raw eggs is best.' -> 'Raw eggs are best.', 'The dogs was barking.' -> 'The dogs were barking.', and 'I should of went home.' -> 'I should have gone home.' while guarding against false positives like 'One of the raw eggs is cracked.' or 'Physics is hard'.",
          "These clause fixes happen as you type, the same way as a spelling correction, with nothing to accept: 'we was' -> 'we were', 'it's suppose to' -> \"it's supposed to\", 'The list of items are' -> 'The list of items is', and a small word typed twice ('to to') loses the repeat. Valid English stays as typed: 'I was', 'if it were me', 'does he have', 'had had' and 'really really' are never changed. A double Backspace undoes any of them like any other correction.",
        ],
      },
      {
        id: "double-backspace-undo",
        heading: "Deliberate Double-Backspace Undo & Suggested Dictionary Words",
        paragraphs: [
          "A fast typist often presses a single Backspace subconsciously to delete a trailing space. Therefore, the first Backspace after an autocorrection is always a normal edit (deleting only the delimiter).",
          "Pressing Backspace a second consecutive time triggers TransactionLedger.consume_for_reversal(), restoring your exact original token ('received' -> 'recieved') and arming a one-shot suppression for that token instance.",
          "When you undo a correction and then finish the word exactly as you typed it (a space, Enter or punctuation), Typen takes that as meaning it: a word that is not already in the dictionary ('Chiamaka', 'innit') is learned and not corrected again. A real dictionary word that you restored is only remembered for that surrounding word, so a slip like 'then' / 'than' keeps being corrected elsewhere. If you keep editing the restored word instead, nothing is learned. Ignoring an underlined spelling with **Delete** learns the word the same way. How many undos it takes is set under Dictionary -> Add it automatically after (one by default; Never only collects the words in the Suggested list there, for you to add or dismiss).",
        ],
      },
      {
        id: "suggestions-and-underlines",
        heading: "Inline Suggestions, Doubtful-Word Underlines & Context",
        paragraphs: [
          "Suggestions appear by default as a small pill just ahead of the caret that stays within about two inches and moves aside instead of covering the text you are typing. In-line ghost text at the caret is available under Corrections -> Display style; it stays in-line from one suggestion to the next and uses the pill where the app does not expose an exact caret. Each style has its own horizontal placement setting. A word you have finished is never stretched into a rarer one or a proper noun ('was' does not become 'Washington'), and a suggestion only starts with a capital letter when the sentence really is starting. Predictions learn from what you write: a word or phrase you use often after another ('thanks mate', 'talk soon') is offered ahead of the general one after a couple of uses, and a phrase that starts with your own habit is never stretched with words you do not write. When a suggestion is too long for the pill, what you typed is shortened with an ellipsis ('…items are -> is') and the suggestion stays whole. Accept with **Tab**. A quick double space (which still gives a full stop when no suggestion is showing) or Right Arrow can be added under Corrections -> Accept suggestion with, and the suggestion's size and opacity can be set there too.",
          "When Typen is not sure enough to change a word on its own, it leaves your text alone and underlines the word with a thin red wavy line, but only where the app exposes the exact position of the word. The underline never takes clicks. **Right-click** the word and a pill with the suggestion appears above it: **Tab** applies it, **Delete** ignores it for good, and Esc or a click elsewhere dismisses it. Nothing happens on hover, and the app's own right-click menu is left alone: the pill goes above the word when that menu opens downward and below it when the menu opens upward. Grammar and missing-word findings from the sentence checker are flagged the same way, but only when the checker swapped a small word (is / are, their / there, a / an), added one, or changed a word into another form of itself; a change of wording or style is never underlined. A change only the on-device grammar model or the accuracy boost suggests (not the built-in grammar rules) is underlined only when the grammar model, scoring that one change on its own, clearly prefers it. A repeated or unneeded word ('it is is', 'more better') is underlined with an offer to remove it, and 'datas' / 'informations' with 'data' / 'information'. The last word of a sentence still being typed waits for the next word. Every re-check after a pause can take an underline back: if new words make the sentence correct, the underline (and its pill) goes away. A spelling is underlined only when it looks like a slip of the keys (one or two letters off, same first letter), never a word that is merely unfamiliar, a real dictionary word, a capitalised word in the middle of a sentence (usually a name) or a word you have typed more than once. The right-click works even while the app's own menu is open: Typen closes that menu when you accept or ignore the suggestion. The live demo on this site underlines and offers suggestions the same way. Turn the underlines off under Corrections -> Underline doubtful words.",
          "Real-word and confusion checks now look at up to four words before the word you just typed (and the next word on the retroactive pass), so 'they all were' or 'better by a lot than' are resolved correctly. Undoing a real-word correction, or ignoring an underlined grammar suggestion, is remembered for that surrounding word only; the same correction keeps working elsewhere.",
        ],
      },
    ],
  },
  {
    slug: "customisation",
    title: "10-Screen Desktop Customisation UI & Local IPC Guide",
    shortTitle: "Desktop Customisation UI",
    category: "Desktop App",
    summary:
      "Walkthrough of all 10 screens in the PySide6-Essentials + Qt Quick/QML Settings application and the authenticated Local IPC protocol.",
    readingTime: "7 min read",
    sections: [
      {
        id: "out-of-process-ipc",
        heading: "Out-of-Process UI & Authenticated Local IPC",
        paragraphs: [
          "The Settings interface (typen-settings) never opens SQLite for direct writes while the daemon is active, and never loads duplicate mmap lexicon files. Instead, it connects to LocalIPCServer inside typen-daemon over a Windows Named Pipe or a 0600 Unix Domain Socket (~/.typen_desktop/ipc.sock).",
          "Every request is authenticated using a 256-bit random hex token stored in ~/.typen_desktop/ipc.token (chmod 0600). Changes made in any screen update the daemon's zero-latency PreferenceMemoryOverlay between keystrokes.",
        ],
      },
      {
        id: "ten-screens-walkthrough",
        heading: "All 10 Desktop Customisation Screens",
        paragraphs: [
          "The left navigation rail provides instant access to all 10 customisation domains:",
        ],
        bullets: [
          "1. Overview: Live system hook status, Pause/Resume toggle, active English variant, mmap lexicon word count, and privacy-preserving LocalInsightsStore counters.",
          "2. General: Launch at OS login (Windows Run registry key / macOS LaunchAgents plist), global hotkeys (Ctrl+Shift+R rewrite, Ctrl+Alt+P pause), and One-Click Privacy Wipe.",
          "3. Dictionary: Search, add, and delete custom words; review Suggested Words captured from double-Backspace reverts; and bulk Import/Export via CSV or portable JSON.",
          "4. Languages: Switch between EN_GB (British), EN_US (American), EN_CA (Canadian), EN_AU (Australian), and UNIVERSAL English, and toggle the 6 Domain Vocabulary Packs.",
          "5. Corrections: Tune the Aggressiveness slider (0.50 to 1.50), toggle punctuation assistance, double-space period, and auto-capitalisation, and manage Rejected Pairs (Never Correct) and Preferred Variants (Always Prefer).",
          "6. Intelligence: Inspect Layer 2 Local AI hardware acceleration (DirectML / CoreML / AVX2) and configure Layer 3 BYOK Cloud AI keys, Local-Only Lockdown, and daily/monthly USD spend caps.",
          "7. Profiles: Configure per-application profiles (e.g. code.exe vs winword.exe) with custom aggressiveness, punctuation, and domain packs.",
          "8. Text Expansion: Create and edit snippets (;sig, @@email) with dynamic {{date}} and {{time}} macros.",
          "9. Updates: Independently manage Desktop App updates, Zstandard delta Language Intelligence updates (with one-click Rollback to Last Known Good), and Local AI Model downloads.",
          "10. About: Version, MIT licence, link to the source and a button to support the project with a donation.",
        ],
      },
      {
        id: "lgplv3-compliance",
        heading: "Qt 6 / PySide6-Essentials LGPLv3 Compliance Architecture",
        paragraphs: [
          "Typen depends exclusively on PySide6-Essentials (QtCore, QtGui, QtQml, QtQuick, QtQuickControls2, QtQuickLayouts, QtQuickDialogs, QtSvg) under the GNU Lesser General Public License v3 (LGPLv3).",
          "GPLv3-only modules (such as QtCharts, QtGraphs, QtQuick3D, and QtVirtualKeyboard) are strictly excluded and verified at both runtime and build time via src/typen/ui/lgpl_compliance.py. Packaging uses one-folder (never one-file) mode so any Qt shared libraries (.dll / .dylib / .so) remain user-replaceable on disk. The current Windows build does not bundle Qt at all; it ships the native fallback Settings window.",
        ],
      },
    ],
  },
  {
    slug: "productivity",
    title: "Productivity: Snippets, Domain Packs, Read Aloud & App Profiles",
    shortTitle: "Productivity",
    category: "Features",
    summary:
      "Expand text snippets with dynamic date/time macros, enable the 14 specialised domain vocabulary packs, have any text read aloud, and tailor typing behaviour per application.",
    readingTime: "6 min read",
    sections: [
      {
        id: "snippet-engine",
        heading: "Text Expansion Snippets & Dynamic Macros",
        paragraphs: [
          "SnippetEngine (src/typen/productivity/snippet_engine.py) expands a trigger only when it is typed with the snippet prefix (`;` by default, or `@@` / `//` in Settings). A snippet saved as `addr` expands when you type `;addr`; typing plain `addr` always stays a normal word, so assigning a shortcut never takes a word away from you. Triggers are stored without the prefix, so changing the prefix keeps every snippet working.",
          "Expansions support automatic UTC/local template interpolation via {{date}} and {{time}}.",
        ],
        codeBlock: {
          language: "json",
          title: "Example Snippet Definitions",
          code: `[
  {
    "trigger": "sig",
    "expansion": "Best regards,\\nthe Typen team",
    "description": "Standard email sign-off (type ;sig)"
  },
  {
    "trigger": "stamp",
    "expansion": "Reviewed on {{date}} at {{time}} UTC",
    "description": "Audit timestamp macro (type ;stamp)"
  }
]`,
        },
      },
      {
        id: "domain-vocabulary-packs",
        heading: "14 Bundled Domain Vocabulary Packs",
        paragraphs: [
          "Domain packs overlay several hundred specialist words, correctly cased names and a direct-typo table each onto the active ResourceBundle without bloating baseline memory. Names that are also everyday words ('signal', 'slack', 'word') are only capitalised when the context says they are a name, so turning a pack on never makes ordinary sentences look odd.",
        ],
        bullets: [
          "programming: Kubernetes, PostgreSQL, idempotency, kubectl, GraphQL, PyTorch.",
          "medicine: arrhythmia, pharmacokinetics, ophthalmology, cholecystectomy.",
          "finance: reconciliation, amortisation, EBITDA, fiduciary, derivatives.",
          "law: jurisprudence, indemnification, affidavit, estoppel, habeas corpus.",
          "business: deliverables, stakeholder, procurement, HubSpot, OKRs.",
          "academic: epistemology, historiography, econometrics, longitudinal.",
          "engineering: torque, cantilever, impedance, thermocouple, SolidWorks.",
          "science: mitochondria, stoichiometry, chromatography, exoplanet.",
          "design: kerning, wireframe, affordance, design tokens, InDesign.",
          "marketing: retargeting, attribution, ROAS, lookalike audiences.",
          "education: formative, scaffolding, SENCO, EHCP, Ofsted.",
          "gaming: respawn, cooldown, metroidvania, PlayStation, Valorant.",
          "uk-public (NHS & UK public sector): safeguarding, commissioning, councillor, DWP, HMRC.",
          "african-names (Nigerian & African names and places): Chukwuemeka, Oluwaseun, Lagos, Abuja, jollof.",
        ],
      },
      {
        id: "read-aloud",
        heading: "Read Aloud",
        paragraphs: [
          "Select text in any app and press **Ctrl+Alt+S** (change it under General → Shortcuts) to hear it. With nothing selected, Typen reads the whole text field. Press the shortcut again, or Esc, to stop. The tray menu has a **Read aloud** item too; because opening the menu takes focus away from the field, it falls back to whatever text is on the clipboard. Where an app does not expose its text to accessibility tools (some browsers and games), the shortcut falls back to copying the selection and restoring your clipboard afterwards.",
          "The Kokoro model is released from memory after five idle minutes. Password fields are never read. Two voices are available, both entirely on this computer, and playback starts without clipping the first word:",
        ],
        bullets: [
          "**Kokoro** (recommended): the open-weight Kokoro-82M neural voice, about 115 MB, downloaded from General → Read aloud and verified against pinned SHA-256 hashes. Auto picks a British voice for British, Australian and similar English variants and an American voice otherwise; the download includes four starter voices (Sarah and Puck, American; Isabella and Daniel, British), and any other English voice can be added one at a time. Star voices under All voices to put them in the Voice row; Auto uses Sarah, or Isabella for British English. Needs the optional speech runtime (`pip install typen[speech]`; bundled in the desktop builds).",
          "**System voice**: Windows SAPI, macOS `say` or Linux `spd-say` / `espeak-ng`. Works with no download and is the automatic fallback.",
        ],
      },
      {
        id: "app-profiles",
        heading: "Per-Application Typing Profiles",
        paragraphs: [
          "ApplicationProfileManager automatically adapts correction behaviour when you switch windows. For example, in Visual Studio Code (code.exe), punctuation assistance, double-space periods, and auto-capitalisation are disabled while the 'programming' domain pack is active. In Microsoft Word (winword.exe), Typen leaves punctuation to Word's own AutoCorrect and enables the 'business' + 'academic' packs.",
        ],
      },
    ],
  },
  {
    slug: "ai-intelligence",
    title: "AI: Layer 2 Local Models & Layer 3 BYOK Cloud AI",
    shortTitle: "Local & BYOK AI",
    category: "Features",
    summary:
      "Hardware-aware local ONNX/GGUF sentence analysis (400ms Pause Pill & Ctrl+Shift+R hotkey) and consent-gated BYOK Cloud AI with hard USD spending limits.",
    readingTime: "6 min read",
    sections: [
      {
        id: "three-layer-intelligence",
        heading: "The 3-Layer Intelligence Hierarchy",
        paragraphs: [
          "Typen strictly separates real-time keystroke correction from heavy neural inference so typing latency never degrades:",
        ],
        bullets: [
          "Layer 1 (Always-On, < 0.4ms): Deterministic mmap Lexicon + SymSpell + Trigram Context Model + Confusion Sets.",
          "Layer 2 (Local AI, On-Device): a grammar model (T5-mini, ONNX, about 58 MB) built into Typen checks a sentence in about 40 ms after a >= 400ms pause at a sentence boundary (non-focus-stealing Pause Pill) or via the explicit Ctrl+Shift+R hotkey. Each of its changes is scored on its own, and only the ones it clearly prefers are kept. Narrow rules for common errors the model misses (pronoun case such as 'Me and him went' or 'between you and I', 'Who's book', 'more easier', 'enjoys to swim', 'don't have no', a missing possessive apostrophe as in 'my mums house') run in the same check. The optional accuracy boost adds a small language model on top.",
          "Layer 3 (BYOK Cloud AI, Explicit Invocation Only): Direct HTTPS calls to OpenAI, Anthropic, Gemini, or custom OpenAI-compatible endpoints using your own API key stored in OS Keyring.",
        ],
      },
      {
        id: "layer2-hardware-selection",
        heading: "Layer 2 Hardware Detection & Idle Unloading",
        paragraphs: [
          "LocalModelManager.detect_hardware_profile() inspects CPU cores, system RAM, and platform accelerators (DirectML on Windows, CoreML on macOS, CPU-AVX2 on Linux).",
          "The grammar model ships inside the app, so it works from the first launch with nothing to download, and it can't be removed. The **accuracy boost** (Settings -> Intelligence -> On-device models) is an optional download of about 1.1 GB for computers with at least 8 GB of RAM: Qwen2.5 1.5B (Apache-2.0) and the matching llama.cpp runtime (MIT), both checked against fixed SHA-256 fingerprints. It runs as a private llama.cpp process on this computer only, reachable from Typen alone and closed together with it, and uses about 1.5 GB of RAM while loaded. It joins the pause check, which then takes about half a second, and its findings are only ever underlined, never applied on their own. A finding is kept only if it swaps a small grammar word, a sound-alike or another form of the same word; rewording, British-to-American spelling, dropped words and changes the grammar model strongly disagrees with are thrown away. In Typen's benchmark of 157 common errors it raises the share caught from 147 to 150, without flagging any of 342 correct sentences.",
          "To preserve system memory, if no sentence evaluation occurs for 300 seconds (MODEL_IDLE_UNLOAD_SECONDS), the local model automatically unloads from RAM until needed again.",
        ],
      },
      {
        id: "layer3-byok-guardrails",
        heading: "Layer 3 BYOK Consent, OS Keyring & Spending Circuit Breakers",
        paragraphs: [
          "Cloud AI is never invoked during ordinary background typing. Even when explicitly invoked, BYOKProviderManager enforces four mandatory guardrails:",
        ],
        bullets: [
          "1. OS Keyring Storage: API keys are stored in Windows Credential Locker or macOS Keychain via keyring and scrubbed from all logs by SecretRedactingFilter.",
          "2. Explicit Transmission Disclosure & Consent: Requires user_consented=True or global consent opt-in before a single byte leaves the machine.",
          "3. Local-Only Lockdown Switch: A master circuit breaker in SpendingController that blocks all outbound AI network calls with LocalOnlyLockdownError.",
          "4. Hard Daily & Monthly USD Spend Caps: UsageTracker logs token counts (never prompt text) in ai_usage.sqlite3 and halts requests once daily ($2.00 default) or monthly ($15.00 default) limits are reached.",
        ],
      },
    ],
  },
  {
    slug: "security-privacy",
    title: "Security, Privacy & Cryptographic Update Architecture",
    shortTitle: "Security & Privacy",
    category: "Security",
    summary:
      "How Typen guarantees zero keystroke logging, automatic password field exclusion, Ed25519 manifest verification, and atomic Zstandard delta updates.",
    readingTime: "5 min read",
    sections: [
      {
        id: "zero-keylogging-guarantee",
        heading: "Zero Keystroke Logging & Ephemeral Memory Buffers",
        paragraphs: [
          "Typen is architected so that your typed documents, messages, and passwords can never be reconstructed from disk. SQLitePreferenceStore (preferences.sqlite3) stores only your explicit custom dictionary words, rejected correction pairs, preferred variants, and aggregate counters.",
          "The active word buffer holds at most the single word currently being typed, and the context ring buffer holds at most 5 integer word IDs—both flushed immediately on every window switch or mouse click.",
          "Two things are kept beyond that, both on your computer only. Your personal prediction model remembers words and the pairs they often follow, so predictions improve. Typen Wrapped, described below, keeps encrypted per-year counts.",
        ],
      },
      {
        id: "typen-wrapped",
        heading: "Typen Wrapped: What Is Counted and When You See It",
        paragraphs: [
          "Wrapped is a year-end recap built from counts, never sentences. It records how often you use each word that is in Typen's dictionary, when you type (hour and weekday), your speed, how many fixes were needed and which app you were in. Names, passwords and anything outside the dictionary are never recorded, and neither is word order.",
          "Each year is stored in its own encrypted record (AES-256-GCM) in wrapped.sqlite3 in your data folder, with the key held in your operating system's credential store and a protected backup beside it. Nothing is uploaded.",
          "The year being collected is sealed, even from you. It opens automatically at 00:00 UTC on the Monday of New Year's Eve week and stays visible until 31 January. The Wrapped page shows when the next one opens in your own time zone. The cards play by themselves like a status update: click the right side or press the right arrow for the next card, the left side or left arrow to go back, and hold or press Space to pause. The cards are animated as they play, and stay still if animations are turned off in Windows. Save and Share each let you pick one card or the whole deck, as pictures or as an MP4 video, in the shape you are viewing (Story or Square); Share sends them to other apps through the Windows share sheet. Copy puts the current card on the clipboard. Past years can be revisited at any time. Typen asks once what to call you; your nickname greets you on the first card, the persona card and the recap, and you can change or clear it on the Wrapped page. It is stored on this computer and only leaves it on a card you share. Wrapped is read-only: no setting, button or command in Typen deletes or edits it. Pausing the 'Keep counting for Wrapped' setting only stops new counting.",
          "Only uninstalling Typen erases Wrapped. The uninstaller warns that it will be lost forever, and offers to keep your data and preferences in a folder Typen finds again if you reinstall.",
        ],
      },
      {
        id: "password-and-app-exclusions",
        heading: "Automatic Password Field & Security App Exclusions",
        paragraphs: [
          "Before evaluating any keystroke, the platform FocusInspector checks the active window and UI control:",
        ],
        bullets: [
          "Windows (Win32FocusInspector): Inspects Win32 window styles for ES_PASSWORD and excludes password managers (1password.exe, bitwarden.exe, keepassxc.exe, dashlane.exe).",
          "macOS (MacAXFocusInspector): Checks AXSubrole == 'AXSecureTextField' and Quartz IsSecureEventInputEnabled().",
          "Linux (X11FocusInspector / WaylandIBusEngineAdapter): Inspects window class exclusions and IBUS_INPUT_PURPOSE_PASSWORD.",
        ],
      },
      {
        id: "signed-delta-updates",
        heading: "Ed25519-Signed Zstandard Delta Updates & Atomic Rollback",
        paragraphs: [
          "Language Intelligence Library updates (.tar.zst and .patch.zst) are decoupled from application binary updates. LanguageResourceUpdater verifies the Ed25519 signature over the canonical release descriptor, checks the SHA-256 digest, blocks any archive containing path traversal ('..') or executable extensions (.exe, .dll, .so, .dylib, .py, .sh), verifies per-artifact hashes in manifest.json, and performs a pre-flight smoke load before atomically swapping active_version.json.",
          "If any check fails, or if you click 'Rollback to Last Known Good' in the Updates screen, ResourceManager immediately falls back to last_known_good_dir or the bundled baseline.",
        ],
      },
    ],
  },
  {
    slug: "open-source",
    title: "Open Source, Free for Everyone, Funded by Donations",
    shortTitle: "Open Source & Donations",
    category: "Project",
    summary:
      "Typen is MIT-licensed with a single edition and no trial, licence key or activation. How the project is funded, what changed from the earlier commercial betas, and how to contribute.",
    readingTime: "3 min read",
    sections: [
      {
        id: "one-edition",
        heading: "One Edition, Nothing Locked",
        paragraphs: [
          "Typen has exactly one build and it contains everything: the offline correction engine, every English variant and domain vocabulary pack, per-application profiles, text-expansion snippets, local insights, and the Local AI and BYOK Cloud AI screens. There is no trial, no licence certificate, no device lock and no account.",
          "Internally the daemon, the IPC server and the Settings controller still ask a single EntitlementManager whether a feature is allowed. In Typen that object always answers yes; it is kept only so a fork that wants gating has exactly one class to replace.",
        ],
      },
      {
        id: "funding",
        heading: "Donations Only",
        paragraphs: [
          "The project has no paid tier and never will. It is funded by donations through typen.org/donate, which pay for code-signing certificates, CI minutes for three platforms, hosting for the site and live demo, and the time that goes into lexicon curation and bug fixes. Donating changes nothing in the app.",
          "Earlier betas (1.2.0-beta.3 and before) shipped Standard and Pro licences, a 14-day trial and a payment integration. All of that code has been removed from the repository, not merely disabled. Anyone who bought a licence simply has the same Typen as everyone else now, with nothing to activate.",
        ],
      },
      {
        id: "github-organisation",
        heading: "Official GitHub Organisation & Focused Repositories",
        paragraphs: [
          "Typen lives under the official TypenApp GitHub organisation (github.com/TypenApp) across four focused repositories so that the desktop application, the global language library, optional AI resources and documentation each have a clear home, release history and issue tracker:",
        ],
        bullets: [
          "github.com/TypenApp/typen — Main desktop application, OS keyboard hooks, Settings UI, installers and public website.",
          "github.com/TypenApp/language-data — Global English lexicon pipeline, confusion sets, domain vocabulary packs and held-out quality corpus.",
          "github.com/TypenApp/model-resources — Optional Layer 2 on-device ONNX / GGUF grammar and rewrite model descriptors and Ed25519 signing tools.",
          "github.com/TypenApp/docs — Product guides, architecture specifications and CLI reference.",
        ],
      },
      {
        id: "licence-and-contributing",
        heading: "MIT Licence & Contributing",
        paragraphs: [
          "The source is published under the MIT licence: you may read, build, modify and redistribute it, including commercially, as long as the copyright notice is preserved. Bundled third-party components (SCOWL/ESDB word lists, Qt / PySide6-Essentials under LGPLv3, PyInstaller, Python libraries) keep their own licences, listed in LICENSE.",
          "The most useful contributions are correction reports: a misspelling the engine misses, or a correction it should not have made. Open a Correction Report in TypenApp/language-data or TypenApp/typen; accepted reports become held-out test cases in tests/test_engine_quality_heldout.py, whose thresholds are only ever raised. Platform testing, packaging fixes, documentation improvements and pull requests are equally welcome.",
        ],
        codeBlock: {
          language: "bash",
          title: "Build from source",
          code: `git clone https://github.com/TypenApp/typen.git && cd typen
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,ui]"
pytest
python -m typen.launcher --headless-check`,
        },
      },
    ],
  },
  {
    slug: "cli-reference",
    title: "CLI Entry Points, Local Sandbox & Lexicon Pipeline Reference",
    shortTitle: "CLI & Pipeline Reference",
    category: "Developers",
    summary:
      "Command-line reference for typen, typen-daemon, typen-settings, typen-sandbox, and the ESDB/SCOWL binary lexicon compiler (typen-pipeline).",
    readingTime: "5 min read",
    sections: [
      {
        id: "cli-commands",
        heading: "Installed CLI Entry Points (pyproject.toml)",
        paragraphs: [
          "The packaged typen.exe accepts --settings, --headless-check, --no-tray, --data-dir, --version, --stop, --safe-mode and --resume. The uninstaller also uses --keep-user-data (leave your data for a reinstall to restore) and --erase-user-data, which deletes nothing unless --confirm is also given. From a source checkout, Typen registers these command-line entry points in pyproject.toml:",
        ],
        codeBlock: {
          language: "bash",
          title: "CLI Commands Reference",
          code: `# 0. Same entry point as the packaged executable (service + tray, or --settings)
typen --data-dir ~/.typen_desktop
typen --settings

# 0b. Service control: shut down cleanly, start without hooks, or leave safe mode
typen --stop
typen --safe-mode
typen --resume

# 1. Start only the background hook daemon & Local IPC server (foreground, Ctrl+C to stop)
typen-daemon --live --data-dir ~/.typen_desktop

# 2. Launch the out-of-process Settings UI (QML when PySide6 is installed)
typen-settings --data-dir ~/.typen_desktop

# 3. Run headless health check of all UI controller screens & SQLite store
typen-settings --headless-check

# 4. Launch the Controlled Local Browser Sandbox on http://127.0.0.1:8765
typen-sandbox --host 127.0.0.1 --port 8765

# 5. Compile & cryptographically sign a language resource bundle
typen-pipeline build --version 2.0.0 --out-dir ./build/en_2.0.0`,
        },
      },
      {
        id: "local-sandbox",
        heading: "Testing Safely with typen-sandbox",
        paragraphs: [
          "During development or evaluation, typen-sandbox starts a local HTTP server on 127.0.0.1:8765 connected to the real Python InputSessionManager and TypenEngine with dry_run_hooks=True.",
          "Every keystroke in the browser textarea is serialized and evaluated against the mmap lexicon, displaying live telemetry for Active Word Buffer, Caret State, Sentence Capitaliser, Undo Transaction Slot, and evaluation latency in milliseconds.",
          "The same code powers the demo on this website. The site never simulates corrections: /api/demo is a Python serverless function that imports the engine and the en_base resources vendored from the same commit, and every visitor gets an isolated session (own word buffer, undo ledger and custom dictionary) keyed by an X-Session-Id header. Because a request may land on a fresh instance, each keystroke also carries the text before the caret and the visitor's dictionary words, from which a new instance primes an equivalent session without re-correcting anything. During local development `next dev` proxies /api/demo to typen-sandbox on 127.0.0.1:8765 instead.",
        ],
      },
      {
        id: "binary-pipeline",
        heading: "ESDB / SCOWL Lexicon Ingestion & Binary Compilation Pipeline",
        paragraphs: [
          "The offline build pipeline (pipeline/ingest.py, pipeline/validate.py, pipeline/compile_binary.py, pipeline/sign_release.py) ingests over 464,000 attested English words and inflections from SCOWL/ESDB (up to level 100, including dialect-tagged headwords and irregular forms) and the comprehensive English dictionary JSON, ranks every word by wordfreq corpus frequency, strips known misspellings so corpus noise never validates a typo, adds technical and modern vocabulary, compiles zero-copy binary artifacts (lexicon.bin, symspell_idx.bin, context_ngram.bin), and packages Zstandard full and delta archives signed with Ed25519.",
        ],
      },
    ],
  },
];

export function getDocBySlug(slug: string): DocArticle | undefined {
  return DOC_ARTICLES.find((doc) => doc.slug === slug);
}
