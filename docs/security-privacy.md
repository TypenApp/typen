# Security, Privacy & Cryptographic Update Architecture

> **Security** · 5 min read  
> How Typen guarantees zero keystroke logging, automatic password field exclusion, Ed25519 manifest verification, and atomic Zstandard delta updates.

## Contents

1. [Zero Keystroke Logging & Ephemeral Memory Buffers](#zero-keylogging-guarantee)
2. [Typen Wrapped: What Is Counted and When You See It](#typen-wrapped)
3. [Automatic Password Field & Security App Exclusions](#password-and-app-exclusions)
4. [Ed25519-Signed Zstandard Delta Updates & Atomic Rollback](#signed-delta-updates)

---

<a id="zero-keylogging-guarantee"></a>
## Zero Keystroke Logging & Ephemeral Memory Buffers

Typen is architected so that your typed documents, messages, and passwords can never be reconstructed from disk. SQLitePreferenceStore (preferences.sqlite3) stores only your explicit custom dictionary words, rejected correction pairs, preferred variants, and aggregate counters.

The active word buffer holds at most the single word currently being typed, and the context ring buffer holds at most 5 integer word IDs—both flushed immediately on every window switch or mouse click.

Two things are kept beyond that, both on your computer only. Your personal prediction model remembers words and the pairs they often follow, so predictions improve. Typen Wrapped, described below, keeps encrypted per-year counts.

<a id="typen-wrapped"></a>
## Typen Wrapped: What Is Counted and When You See It

Wrapped is a year-end recap built from counts, never sentences. It records how often you use each word that is in Typen's dictionary, when you type (hour and weekday), your speed, how many fixes were needed and which app you were in. Names, passwords and anything outside the dictionary are never recorded, and neither is word order.

Each year is stored in its own encrypted record (AES-256-GCM) in wrapped.sqlite3 in your data folder, with the key held in your operating system's credential store and a protected backup beside it. Nothing is uploaded.

The year being collected is sealed, even from you. It opens automatically at 00:00 UTC on the Monday of New Year's Eve week and stays visible until 31 January. The Wrapped page shows when the next one opens in your own time zone. The cards play by themselves like a status update: click the right side or press the right arrow for the next card, the left side or left arrow to go back, and hold or press Space to pause. The cards are animated as they play, and stay still if animations are turned off in Windows. Save and Share each let you pick one card or the whole deck, as pictures or as an MP4 video, in the shape you are viewing (Story or Square); Share sends them to other apps through the Windows share sheet. Copy puts the current card on the clipboard. Past years can be revisited at any time. Typen asks once what to call you; your nickname greets you on the first card, the persona card and the recap, and you can change or clear it on the Wrapped page. It is stored on this computer and only leaves it on a card you share. Wrapped is read-only: no setting, button or command in Typen deletes or edits it. Pausing the 'Keep counting for Wrapped' setting only stops new counting.

Only uninstalling Typen erases Wrapped. The uninstaller warns that it will be lost forever, and offers to keep your data and preferences in a folder Typen finds again if you reinstall.

<a id="password-and-app-exclusions"></a>
## Automatic Password Field & Security App Exclusions

Before evaluating any keystroke, the platform FocusInspector checks the active window and UI control:

- Windows (Win32FocusInspector): Inspects Win32 window styles for ES_PASSWORD and excludes password managers (1password.exe, bitwarden.exe, keepassxc.exe, dashlane.exe).
- macOS (MacAXFocusInspector): Checks AXSubrole == 'AXSecureTextField' and Quartz IsSecureEventInputEnabled().
- Linux (X11FocusInspector / WaylandIBusEngineAdapter): Inspects window class exclusions and IBUS_INPUT_PURPOSE_PASSWORD.

<a id="signed-delta-updates"></a>
## Ed25519-Signed Zstandard Delta Updates & Atomic Rollback

Language Intelligence Library updates (.tar.zst and .patch.zst) are decoupled from application binary updates. LanguageResourceUpdater verifies the Ed25519 signature over the canonical release descriptor, checks the SHA-256 digest, blocks any archive containing path traversal ('..') or executable extensions (.exe, .dll, .so, .dylib, .py, .sh), verifies per-artifact hashes in manifest.json, and performs a pre-flight smoke load before atomically swapping active_version.json.

If any check fails, or if you click 'Rollback to Last Known Good' in the Updates screen, ResourceManager immediately falls back to last_known_good_dir or the bundled baseline.

---

*Part of the [Typen Documentation](https://github.com/TypenApp/docs) · [Read on the web](https://typen.org/docs/security-privacy) · [TypenApp on GitHub](https://github.com/TypenApp)*
