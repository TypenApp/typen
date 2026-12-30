# Changelog

Every release of Typen, and what it actually changes for you. The newest release is first.

Typen follows [Semantic Versioning](https://semver.org): `MAJOR.MINOR.PATCH`.

- **MAJOR** changes how Typen behaves in a way you will notice or may need to act on
  (renamed things, moved data, changed defaults).
- **MINOR** adds features and improvements that work without any action from you.
- **PATCH** fixes bugs and changes nothing else.

Each release is tagged `vMAJOR.MINOR.PATCH` and published on
[GitHub Releases](https://github.com/TypenApp/typen/releases) with the section below as its notes.
Releases up to 2.1.0 were published as `-beta` pre-releases; from 3.0.0 on, every release is a plain
`MAJOR.MINOR.PATCH` version.

## [3.8.0] - 2026-12-30

### Added
- **Wrapped cards are animated.** Each card now comes to life: headlines slide in, numbers count up, tiles drop into place, bars grow and lists appear one by one, while the background drifts. Cards wipe into one another, pausing holds the animation where it is, and every card settles on the same picture as before. If you have turned animations off in Windows, the cards stay still.
- **Save or share Wrapped as a video.** Save and Share now offer a video alongside the usual pictures. Pick this card for a short clip, or the whole deck for one video that plays through your year.
- **Separate placement for the word pill and the in-line ghost.** Each suggestion style now remembers its own horizontal position.

### Changed
- **New defaults for suggestions.** Suggestions now appear as a word pill just ahead of the cursor, are accepted with Tab, and use 95% text size. The pill's resting spot is closer to the cursor, and a position you had set for it is kept.
- **A warmer light theme.** The light theme now uses an off-white background, soft charcoal text and white cards with gentle shadows. Dark mode is unchanged.
- **Softer in-line ghost text.** The in-line ghost uses a lighter weight and a softer grey.
- **A livelier website.** The top bar lifts as you scroll, sections fade in, cards respond when you hover over them, and the questions on the Donate page open like the ones on the homepage.

### Fixed
- **The in-line ghost stays in-line after Tab.** Accepting a suggestion no longer turns the next one into a pill.
- **The website demo corrects reliably.** Corrections land where you are typing, including in the middle of the text, Backspace responds at once, and the demo uses the same settings as the app.

## [3.7.1] - 2026-12-29

### Fixed
- **The Wrapped welcome screen is readable in dark mode.** The screen that announces your Wrapped once a year had a white background with white text in dark mode. It now follows your theme, greets you by your nickname, and the cards wait until you open them.
- **Save only saves the shape you are viewing.** Save all images used to save both Story and Square. The new Save button works like Share: pick this card or the whole deck, and you get just the shape on screen.

## [3.7.0] - 2026-12-28

### Added
- **Donations go to typen.org/donate.** The donate page lists Typen's Bitcoin, EVM and Solana wallets, with the coins and networks each one accepts, and a rounded QR code with the Typen mark in the centre. Each wallet card can be collapsed. The tray, the About page, the website and the repository funding button all open that page.
- **Typen asks what to call you.** The Overview page asks once for a first name or nickname, and Wrapped greets you by it: 'Ada's year in words' on the first card, 'Ada, you are a Night Owl', and 'Ada's 2026 in words' on the recap. The reveal notification uses it too. Change or clear it any time on the Wrapped page. It stays on this computer unless you share a card.

## [3.6.0] - 2026-12-28

### Improved
- **Missing apostrophes in 'I'll', 'he'll', 'she'll' and 'we'll' are put back far more often.** Typen used to restore 'ill', 'hell', 'shell' and 'well' only before a handful of words. It now recognises several hundred everyday verbs and common adverbs after them, so 'Tomorrow ill text you' and 'I think hell probably come' are fixed as you type. 'He fell ill', 'Hell yes', 'Well done' and 'Shell shock' stay exactly as typed. 'hed' and 'wed' get the same treatment.
- **More possessives are fixed while you type.** 'todays', 'everyones', 'somebodys' and the like gain their apostrophe, and 'its mine' or 'its yours' becomes 'it's'.
- **Possessive nouns are underlined on pause.** 'my mums house', 'the dogs bone' and 'Johns car' are offered as 'mum's', 'dog's' and 'John's' in the Pause Pill. Plurals such as 'my friends came' or 'the sales team' are left alone.

### Fixed
- **Splitting joined words no longer eats a letter.** When Typen was briefly behind your typing, the Space after a run-together word could be held back and then lost, so 'thegame' became 'th game' instead of 'the game'. The Space now always reaches the app.
- **The last Wrapped card reads clearly.** Each number sits right under its own label instead of next to the label below it.
- **Wrapped starts over when you come back.** Leaving the Wrapped page and returning plays the cards from the first one again.

## [3.5.0] - 2026-12-28

### Added
- **The grammar model is built in.** The on-device grammar model now comes with Typen (the download is about 58 MB larger), so sentence checks after a pause work from the first launch with nothing to download. A copy you downloaded earlier is removed to free the space.
- **An optional accuracy boost.** In Settings, Intelligence, On-device models, you can download a small language model (Qwen2.5 1.5B with the llama.cpp runtime, about 1.1 GB, for computers with 8 GB of RAM or more). It runs privately on this computer and joins the check after a pause, which then takes about half a second. Its findings are only underlined, never applied on their own, and anything that rewords your sentence or changes your spelling style is thrown away. In Typen's benchmark of 157 common errors it raises the share caught from 147 to 150, without flagging any of 342 correct sentences.

- **More grammar caught after a pause** (130 to 147 of 157 in Typen's benchmark, with no correct sentence flagged): 'Me and him went' (He and I), 'Her and I are' (She and I), 'between you and I' and 'invited my wife and I' (me), 'Who's book is this?' (Whose), 'he don't' (doesn't), 'don't have no' (any), 'most smartest' and 'more easier', 'This books are' (These), 'It is is', 'enjoys to swim' (swimming), 'principle reason' (principal), 'was board' (bored), 'He through the ball' (threw), 'Where is the scissors?' (are), ', than we' (then), 'The manager have' (has) and 'The results is' (are). They are underlined and offered in the pause pill, never changed while you type.

### Changed
- **The grammar model's changes are checked one by one.** Each change is scored on its own, and only the ones the model clearly prefers are kept, so a good fix is no longer lost because the same sentence had a bad one.
- **Repeated and unneeded words are underlined**, such as 'it is is fine' or 'more better', with an offer to remove them.
- **'datas' and 'informations' are underlined** with 'data' and 'information'.
- The smaller language model (Qwen2.5 0.5B) is retired: it caught fewer errors than the built-in grammar model. Its download is deleted to free the space.

### Fixed
- **'This are' and 'That are' at the start of a sentence** become 'These are' and 'Those are'.
- 'their' / 'there', 'two child', 'café' and typos of verb forms such as 'He gose' are corrected more reliably.
- 'Our landlord wants the rent early' is no longer changed to 'to rent'.

## [3.4.0] - 2026-12-28

### Added
- **Wrapped plays like a status.** The viewer moves through your cards by itself, with a progress bar at the top. Click the right side for the next card and the left side to go back, hold to pause, or use the arrow keys and Space. It pauses while Typen is in the background.
- **Share your Wrapped.** Share sends this card, or the whole deck in the size you picked (Story or Square), through the Windows share sheet. Where sharing isn't available, the images are copied so you can paste them anywhere.
- **A progress bar for saving.** Save all images, Copy this card and Share now work in the background and show their progress ("Saving 13 of 42 images…"), instead of looking like nothing happened.
- **A new first card: the days you typed with Typen**, with a rough sense of how much of your year that was. The cards after it say more about what each number means (words per day, time back in hours once it is an hour or more).

### Changed
- **What you see is what you save.** The viewer shows the same images as the download, so they can't differ any more.
- **Cards fit in both sizes.** Square cards no longer cut off long numbers, words or lists; every card is laid out and checked to fit. The bookshelf, accuracy and biggest-day cards were redesigned to read more clearly.
- **Words you insist on are learned.** Undo a correction and finish the word as you typed it, and a word the dictionary doesn't know is learned after one undo (was two). Ignoring an underlined spelling with Delete learns the word too. A real dictionary word you restore is only remembered next to the words around it, so 'then' / 'than' keeps being corrected elsewhere.
- **Smarter underlines.** A change only the on-device model suggests is underlined only when the language model also clearly prefers it. The last word of a sentence you're still typing waits for the next word. Every re-check after a pause can take an underline back when new words make the sentence right, and closes its pill. A spelling is no longer underlined for a real dictionary word, a capitalised word mid-sentence (usually a name), or a word you've typed more than once.
- **British spelling is applied consistently.** About 130 American forms such as 'behaviors', 'defenses' and 'authorized' were accepted in British English by mistake; they are now changed like 'color' to 'colour' already was. To keep -ize spellings, turn on Language -> Oxford -ize spellings.
- Built-in word list **2.1.1**.

### Fixed
- **No fixed dates in Wrapped.** The "How Wrapped works" card no longer names a specific day; it shows when your next Wrapped arrives in your local time, with a countdown.
- **Correct English is left alone:** 'take your time.' is no longer changed to "you're time", 'Ten dollars is' and 'Five kilometres is' keep 'is', and 'There were a lot of' keeps 'were'.
- **British English words that are also American are accepted.** Some words were wrongly treated as American-only, so British English users could see them changed or underlined: 'nights' (to 'knights'), 'check', 'program', 'practices', 'aligned', 'enclosed', 'appalling', 'cancellations', 'practise' and about 50 others.

## [3.3.2] - 2026-12-25

### Fixed
- **Tab applies the suggestion you right-clicked for.** Right-clicking a word moves the caret into it (some apps select the word), so Typen could no longer find the word from the caret, and the Tab went to the app instead. The word is now found where it is underlined on screen, selected exactly and replaced, and while the pill is showing Tab never reaches the app: if the word was changed in the meantime, nothing happens.

## [3.3.1] - 2026-12-23

### Fixed
- **The suggestion pill shows up in WhatsApp Desktop and similar apps.** Apps that host a web page inside a WinUI / XAML window (WhatsApp, and Store apps built the same way) report their host pane as focused, which has no text and no caret, so the pill never knew where to go and stayed hidden. Typen now looks inside that pane for the field that really has the keyboard focus, so the pill, the typing context, the underlines and the right-click suggestions all work there.
- **Typing context stays inside the message box.** In browser-based apps, reading back from the caret could run past the start of the field into the page around it (a chat's history). The read now stops at the start of the field.
- **No capital letter in the middle of a predicted phrase.** A word first learned at the start of a sentence ('There's') was offered with that capital everywhere ('If There's no'). An ordinary word is now offered in lowercase, and a lowercase use replaces a learned capital; names keep theirs ('Lagos').

## [3.3.0] - 2026-12-23

### Changed
- **More fixes happen on their own.** Clause mistakes are now corrected as you type, like a spelling correction, instead of waiting for a pause suggestion: 'we was' -> 'we were', "it's suppose to" -> "it's supposed to", 'The list of items are' -> 'The list of items is', and a small word typed twice ('to to') loses the repeat. A double Backspace undoes them as usual.
- **Predictions follow your habits.** A word you usually write after another ('thanks mate', 'talk soon') is offered ahead of the general choice after a couple of uses, and a phrase that starts with your own habit is no longer stretched with corpus words ('talk soon as possible').
- **The pill shortens what you typed, not the suggestion.** When a suggestion does not fit, the typed part gives way to a leading ellipsis ('…items are -> is'); the suggestion is only cut when it cannot fit on its own.

### Fixed
- **No more capital letters mid-sentence after a pause.** In browsers and Electron apps a slow accessibility read (common after the app has been idle) was taken for a move to another field, which reset the sentence; a failed read now keeps the field. A document that starts with blank lines is no longer taken for an empty one, and when nothing can be read before the caret in a document that has text, Typen no longer guesses that a sentence is starting.
- **Sentence suggestions no longer "correct" valid English**: 'I was' (to 'I were'), 'does he have' (to 'has') and 'if it were' (to 'was') are left alone.

## [3.2.1] - 2026-12-23

**The right-click pill is found again, fewer wrong underlines, and the website matches the app.**

- **Right-clicking an underlined word works in apps whose menu takes the keyboard (Chrome, Electron and Windows
  apps such as Cursor, VS Code and Notepad).** Opening the app's own menu used to look like switching to another
  field, which wiped the underlines and the pill a moment before you could use it. Typen now knows a context menu
  is not a new field, keeps the underlines where they are, and closes the app's menu for you when you accept
  (Tab) or ignore (Delete) the suggestion.
- **Fewer wrong underlines and corrections.** A word is underlined only when it looks like a slip of the keys
  (one or two letters off, the same first letter), never just because it is unfamiliar; grammar and missing-word
  underlines appear only for small-word swaps (is / are, their / there, a / an), added small words, or another
  form of the same word, not for a change of wording. Words such as cafe, uber, bruh, innit, frontend and
  backend are left alone, plurals like APIs, CPUs and LLMs keep their capitals, and Typen no longer splits
  words into fragments ('bruh' into 'br uh', 'innit' into 'inn it').
- **Suggestions no longer assume a new sentence.** A finished word is not stretched into a rarer one or a proper
  noun ('was' into 'Washington', 'and' into 'Andrew', 'hey' into 'Heyday').
- **A suggested rewrite no longer ends your sentence.** The pause suggestion fixes the words in context and leaves the full stop to you: if the checker added a full stop, question mark or exclamation mark you had not typed, it is dropped, and a suggestion that only added one is not shown.
- **The live demo no longer leaves the original word behind.** When you typed quickly, a correction could be applied at the wrong place in the field because the keys typed while the engine was still answering were not counted, so the old word stayed (or the text was scrambled). Corrections are now applied in front of everything typed ahead.
- **The live demo on the website behaves like the app.** It underlines doubtful words with a red wavy line,
  right-click shows the suggestion (Tab applies, Delete ignores), and inline suggestions are accepted with Tab
  or a quick double space, as in the app, instead of the Right Arrow that no longer accepts by default.

## [3.2.0] - 2026-12-23

**Favourite voices, a pill that dodges the app's menu, and fixes.**

- **Favourite voices.** Under General -> Read aloud -> All voices, star any English voice to add it to the
  Voice row; unstar it to remove it. The defaults are Sarah and Puck (American) and Isabella and Daniel
  (British), and they are now the starter voices downloaded with Kokoro. Auto reads in Sarah, or Isabella for
  British English. Existing installs fetch the new starter voices in the background.
- **The suggestion pill avoids the app's right-click menu.** When you right-click an underlined word, Typen
  looks at where the app's own menu opened: if it opened downward the pill sits above the word, if it opened
  upward the pill sits below it, and it moves if the menu appears late. The menu itself is left untouched.
- **The Pause / Resume button in the Settings sidebar stays current** on every page, including after pausing
  from the tray, the hotkey or by holding Esc.
- **"Right -> only" is gone** from Corrections -> Accept suggestion with. If you had chosen it, Typen now uses
  "Tab or Right ->", so the Right arrow keeps working.
- **The suggestion pill shows again.** In 3.1.0 the new underline overlay redeclared a Windows drawing call
  that the suggestion overlay shares, so the pill and ghost text were silently never drawn.
- **Read aloud no longer clips the first word on headsets.** The audio device is opened the moment you press
  the shortcut and kept fed with silence while the first sentence is prepared, with at least 0.6 s of silence
  before speech, so Bluetooth and USB headsets are awake before the first word.

## [3.1.0] - 2026-12-23

**Typing overlay, accepting suggestions, underlines and read-aloud fixes.**

- **Suggestions are accepted with Tab or a quick double space.** A double space only accepts while a
  suggestion is showing; with none showing it still gives a full stop. Right Arrow stays available as an option
  (Corrections -> Accept suggestion with). Accepting no longer drops or doubles a letter: the key is always
  held back and decided once the screen is checked, so a fast Tab can no longer race the suggestion.
- **The suggestion pill stays out of your way.** It is at most about two inches wide, shows only the part you
  are adding (no more repeating the sentence you just typed), sits to the right of the caret, and moves to the
  left of the field or above or below when it would cover what you are typing or run off the screen. New
  **Suggestion opacity** setting (40 to 100 percent).
- **The ghost text sits exactly at the caret.** The position is validated against the real caret and re-checked
  after 120 ms, and Typen falls back to the pill when it cannot be sure.
- **No more frozen context after switching fields.** Moving between fields or windows now clears and re-reads
  the surrounding text, so the same suggestions are no longer repeated.
- **Doubtful words are underlined.** When Typen is not sure enough to change a word, a thin red wavy line marks
  it, but only where the app exposes the exact position of the word. **Right-click** the word to see the
  suggestion above it: **Tab** applies it, **Delete** ignores it, Esc or a click elsewhere closes it. Nothing
  reacts to hovering and the app's own right-click menu is untouched. Spelling, grammar and missing-word
  findings are all flagged. Turn it off under Corrections -> Underline doubtful words.
- **"nice" is no longer turned into "NICE".** Ambiguous acronyms (NICE, and the like) are only capitalised when
  the surrounding words say so, and the language packs were audited so everyday words are never forced into
  capitals.
- **A wider view of the sentence.** Real-word and confusion checks now use up to four words before the word you
  typed, and the next word on the retroactive pass. Undoing a real-word correction, or ignoring an underlined
  suggestion, is remembered for that surrounding word only.
- **Read aloud:** playback no longer clips the first word (one persistent audio stream with a short lead-in),
  four starter voices (American and British, female and male) with every other English voice downloadable one at
  a time, and a clipboard fallback for apps that do not expose their text.

## [3.0.3] - 2026-12-23

- **Linux: the grammar model and natural voice now ship in the AppImage and `.deb`.** The 3.0.2 Linux build
  did not publish, so this is the first Linux release with them. Typen now carries its own copy of PortAudio,
  the library that plays the natural voice, so it no longer depends on `libportaudio2` being installed.
- Windows: no changes from 3.0.2 apart from the version number.
- The macOS build is still not included.

## [3.0.2] - 2026-12-23

Windows only: the Linux build failed its pre-release check and was not published (see 3.0.3).


- **The grammar model and the natural Kokoro voice now work in the downloadable app.** The 3.0.0 and 3.0.1
  installers left out the engines they run on, so downloading either model ended in "failed" or "runtime
  missing" and Typen fell back to your system voice. The engines (ONNX Runtime and the Kokoro speech
  runtime) now ship inside Typen. A Kokoro voice you already downloaded starts working after the update; if
  the grammar model still shows "failed", press Download once more.
- Settings no longer tell you to run `pip install` commands, which only apply to developers running Typen
  from source.
- The app is larger as a result: about 300 MB installed.
- Larger language models (llama.cpp) are still not included in the downloadable app.
## [3.0.1] - 2026-12-22

- The built-in word list that shipped with 3.0.0 is now correctly versioned **2.1.0**. It was rebuilt for
  3.0.0 (new vocabulary packs, proper nouns, the new prediction index) but still said 2.0.0, so word-list
  updates could have treated it as older than it is. Nothing else changes.
- The macOS build is still not included; Windows and Linux only.

## [3.0.0] - 2026-12-22

A big release: Typen is smarter at the words you type, learns what you mean as you write, can read your
writing back to you, and gives you a year-end look at how you wrote. It is also the release where the
product finishes its move from the old name, AutoCorrect, to Typen, so it is a major version.

> **macOS:** the macOS build is not part of this release's downloads yet (macOS is still in alpha and untested on a
> real Mac). It will follow in a later release; Windows and Linux are included.

### Upgrading from 2.x

- **The old name is gone.** The app, the Python package, the command line, environment variables, the named
  pipe, the keyring entry, the data folder, the start-up entry and the Linux package names all say Typen now.
  Your settings, dictionary, snippets and learned words are moved over automatically the first time Typen
  starts; the old `AUTOCORRECT_*` environment variables still work (with a deprecation notice) but will be
  removed in a future major release.
- **Snippets now need their prefix.** A snippet only expands when you type its prefix (`;` by default) before
  the trigger, so ordinary words never expand by accident. Your existing snippets are migrated for you.
- **Predictions accept with Tab by default** and only appear when Typen is reasonably confident, instead of on
  every letter. You can change the accept key in Settings.
- **The Windows uninstaller now asks about your data** (see "Uninstalling" below).

### Corrections

- **its / it's** is decided from the whole phrase instead of a fixed word list. "At its best", "ahead of its
  time" and "its best feature" stay possessive; "it's raining", "it's gone" and "it's been" become the
  contraction, including when a later word shows the first guess was wrong.
- **Proper nouns** are capitalised: names of people and places are capitalised, while words that are also
  ordinary words (bill, may, rose, mark, will, china, turkey, march, august) are only capitalised when the
  surrounding words make the meaning clear. You can turn this off in Settings, under Corrections.
- **Homophones** (their/there, your/you're, to/too and similar) are checked against the sentence.
- **Curly apostrophes** (`’`) are treated like straight ones, so "it’s" is no longer rewritten to "its" and
  Word's smart quotes no longer break the sentence context.
- More contractions are fixed (`itll`, `itd`, `hed`, and `id` or `shed` only when the sentence calls for it),
  and `;word` is never spell-corrected so snippets are left alone.
- A frequency bug in the word list made rare words outrank common ones when completing a prefix. Fixed.

### Prediction

- Predictions come from a large real-text word-sequence model instead of a short list of seed phrases, blended
  with the words you use most and how recently you used them.
- **Multi-word suggestions**: Typen can show a short phrase as ghost text. Tab accepts all of it,
  Ctrl+Right takes one word.
- **British and American English**: predictions follow your chosen variant (`-our`/`-or`, `-ise`/`-ize`,
  `-re`/`-er`, `-ogue`/`-og`, doubled `l`, and many more) instead of mixing both.
- Capitalisation of the first letter is kept when you accept a suggestion.

### On-device AI

- The Intelligence settings now tell the truth about each model: not downloaded, downloading, loading, ready,
  or failed (with the reason). A model is never shown as loaded unless it really is.
- Optional **grammar model** (small, fast ONNX download, verified by checksum) that powers the pause
  suggestion and the Ctrl+Shift+R rewrite.
- Optional **larger language model** (llama.cpp, GGUF) for longer continuations and rewrites, run in the
  background under a strict time limit. Nothing is sent anywhere; everything runs on your computer.

### Microsoft Word and the suggestion pill

- Typen finds the caret in Word reliably, including inside tables, after headings and with Word's smooth caret
  animation, and hides the pill rather than showing it in the wrong place when it cannot.
- Typen works next to Word's own AutoCorrect: it checks what is actually on screen before replacing text and
  steps aside for the capitalisation and spacing Word already does.
- The pill scales with Word's zoom, shows a small "Tab" hint, and no longer covers text when you edit
  mid-line.
- Typen follows each monitor's own scaling (per-monitor DPI), so windows and the pill are sharp and correctly
  placed on mixed-scaling setups.

### Dictionary, snippets and vocabulary

- The Dictionary page refreshes as soon as you open it, and has a "Recently learned" list.
- Words you revert are remembered correctly, and Typen offers to learn a word after you use it twice.
  Hyphenated words and words with apostrophes can be learned too.
- Eight new vocabulary packs (engineering, science, design, marketing, education, gaming, UK public sector
  and health, and African English names and places) and larger existing packs, so specialist words stop
  being "corrected".

### Read aloud

- Select text and press **Ctrl+Alt+S** (or use the tray menu) to hear it read back; with no selection it reads
  the whole field. Press again or Esc to stop.
- Natural voices from the optional **Kokoro** model (downloaded once, runs on your computer), choosing a
  British or American voice to match your spelling. If you do not download it, your operating system's own
  voice is used. Speed and voice are in Settings, under General.

### Typen Wrapped

- A year-end look at how you wrote, shown as a deck of **shareable cards** in the style of a streaming
  service's yearly recap: one big number per card, such as words typed, your typing speed and fastest burst,
  how often you were right first time, keys Typen saved you (with a "that's N paperback pages" comparison),
  time given back, predictions accepted, your top and longest words, your most active hour, your streak and
  biggest day, your vocabulary age, your most-used app, your British or American spelling split, a typing
  personality, and a final recap card.
- Each card exports as a story (1080 x 1920) or a square (1080 x 1080) image to post anywhere.
- **Private by design.** Wrapped counts things; it never stores what you wrote. It is on by default, stays on
  your computer, and is kept in an encrypted file that only Typen can read.
- **Read-only.** There is no way to delete or edit Wrapped inside Typen. The current year stays sealed until
  its reveal, which opens at 00:00 UTC on the Monday of New Year's Eve week and stays up until the end of
  January. Earlier years can be revisited and exported at any time.

### Uninstalling

- The Windows uninstaller explains that Wrapped history and your personal dictionary live in your data folder
  and asks whether to **keep** or **erase** them. Keeping is the default; erasing is the only way Typen data
  is ever deleted. macOS and Linux get the same choice from an in-app Uninstall option.
- If you keep your data and reinstall later, Typen restores it, including the key that unlocks your
  Wrapped history, and welcomes you back.

### Under the hood

- Releases now use plain `MAJOR.MINOR.PATCH` versions and tags (`v3.0.0`) on every platform, and the release
  notes on GitHub are taken from this file.
- The beta update channel now also offers stable releases, so it no longer gets stuck on an old beta.

## [2.1.0] - 2026-11-16

- Predictions appear as true inline ghost text at the caret.
- Domain vocabularies are editable.
- The caret is tracked asynchronously, so typing never waits for it.
- The neural context model is smaller and faster (int8).
- Added an X-axis placement adjustment for the inline suggestion, locked its theme to the app/OS theme and made
  ghost and pill text crisper at 100% scaling.
- The website demo starts faster on a minimal server.

## [2.0.1] - 2026-11-15

- Faster web demo: typing responds instantly.
- Right Arrow and Tab both accept a prediction.
- The caret is clearly visible in the settings window's text fields.
- Faster caret location on the typing hot path.
- Fixed the first word after a click or focus change being ignored, and sentence-start capitalisation being
  lost.

## [2.0.0] - 2026-11-14

- New V2 language engine and word list (464,269 words) that loads instantly from disk.
- The website works across full desktop widths and carries the Typen branding throughout.
- Faster prefix lookups.

## [1.3.2] - 2026-11-08

- The update check shows a message instead of freezing the window.

## [1.3.1] - 2026-11-07

- Fixed the Typen mark and made the update check offer 1.3.1.

## [1.3.0] - 2026-11-07

- The settings window was rebuilt around the Typen look, with a Feedback screen.
- **In-app Update and restart** on Windows, macOS and Linux, with signed updates.
- Corrections: automatic space after sentence punctuation, better clause awareness, more contractions and
  run-together words fixed, and a 10-second Esc to pause that also resumes.
- Language data 1.1.0 adds the Wikipedia common-misspellings list (3,600 direct typo fixes).
- Reliability fixes: stable focus tracking, caret context priming, Return in passive mode and Caps Lock.
- Fixed sentence capitalisation after full stops.
- Windows upgrades happen in place.

## [1.2.0] - 2026-11-04

- First public release under the Typen name, with downloads for Windows, macOS and Linux.
- Open source (MIT): no editions, trials or licence keys.
- macOS and Linux support, with a status indicator for the keyboard hook.
- Many accuracy improvements to candidate ranking, scoring, grammar and punctuation.

[3.0.3]: https://github.com/TypenApp/typen/releases/tag/v3.0.3
[3.0.2]: https://github.com/TypenApp/typen/releases/tag/v3.0.2
[3.0.1]: https://github.com/TypenApp/typen/releases/tag/v3.0.1
[3.0.0]: https://github.com/TypenApp/typen/releases/tag/v3.0.0
[2.1.0]: https://github.com/TypenApp/typen/releases/tag/v2.1.0-beta.1
[2.0.1]: https://github.com/TypenApp/typen/releases/tag/v2.0.1-beta.1
[2.0.0]: https://github.com/TypenApp/typen/releases/tag/v2.0.0-beta.1
[1.3.2]: https://github.com/TypenApp/typen/releases/tag/v1.3.2-beta.1
[1.3.1]: https://github.com/TypenApp/typen/releases/tag/v1.3.1-beta.1
[1.3.0]: https://github.com/TypenApp/typen/releases/tag/v1.3.0-beta.1
[1.2.0]: https://github.com/TypenApp/typen/releases/tag/v1.2.0-beta.3
