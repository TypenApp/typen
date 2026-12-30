# Core Typing Engine, Suffix-Diff Replacement & Undo Mechanics

> **Core Architecture** · 6 min read  
> Deep dive into InputSessionManager, SuffixDiffPlanner, retroactive two-word homophone repair, sentence capitalisation, and deliberate double-Backspace undo.

## Contents

1. [Word Boundary Evaluation & Caret Invalidation](#word-boundary-evaluation)
2. [Flicker-Free Suffix-Diff Replacement (SuffixDiffPlanner)](#suffix-diff-planner)
3. [Retroactive Two-Word Homophone & Subject-Verb Repair](#retroactive-homophones-and-grammar)
4. [Deliberate Double-Backspace Undo & Suggested Dictionary Words](#double-backspace-undo)
5. [Inline Suggestions, Doubtful-Word Underlines & Context](#suggestions-and-underlines)

---

<a id="word-boundary-evaluation"></a>
## Word Boundary Evaluation & Caret Invalidation

Unlike intrusive browser extensions that parse entire DOM trees on every keystroke, InputSessionManager maintains a tiny ephemeral ActiveWordBuffer and a 5-token ContextRingBuffer.

Whenever you click the mouse, press an arrow/navigation key (Left, Right, Home, End), or use any Ctrl/Alt/Cmd shortcut, the word buffer immediately transitions to BufferState.TAINTED. A tainted buffer never backspaces or mutates surrounding text until a clean word boundary restarts.

<a id="suffix-diff-planner"></a>
## Flicker-Free Suffix-Diff Replacement (SuffixDiffPlanner)

When replacing a misspelled token such as 'recieved ' with 'received ', SuffixDiffPlanner computes the longest common prefix ('rec', length 3) and only backspaces the diverging suffix ('ieved', 5 backspaces) before injecting 'eived ' in a single atomic OS input packet.

This eliminates visual caret jitter and prevents race conditions in fast electron, terminal, or rich-text editors.

**SuffixDiffPlanner Example (src/typen/input/diff_planner.py)**

```python
plan = SuffixDiffPlanner.plan(
    original_full="recieved ",
    target_full="received ",
    delimiter_was_suppressed=True,
)
# plan.common_prefix_len == 3 ("rec")
# plan.backspaces_to_send == 5 ("ieved")
# plan.text_to_inject == "eived "
```

<a id="retroactive-homophones-and-grammar"></a>
## Retroactive Two-Word Homophone & Subject-Verb Repair

Some confusions cannot be resolved until the following word is completed. When you type 'your ' followed by 'welcome ', the engine evaluates the two-word bigram at the second word boundary and atomically transforms 'your welcome ' into 'you're welcome ' (preserving initial capitalisation).

Contextual grammar also repairs subject-verb agreement and plural determiners in real time: 'Raw eggs is best.' -> 'Raw eggs are best.', 'The dogs was barking.' -> 'The dogs were barking.', and 'I should of went home.' -> 'I should have gone home.' while guarding against false positives like 'One of the raw eggs is cracked.' or 'Physics is hard'.

These clause fixes happen as you type, the same way as a spelling correction, with nothing to accept: 'we was' -> 'we were', 'it's suppose to' -> "it's supposed to", 'The list of items are' -> 'The list of items is', and a small word typed twice ('to to') loses the repeat. Valid English stays as typed: 'I was', 'if it were me', 'does he have', 'had had' and 'really really' are never changed. A double Backspace undoes any of them like any other correction.

<a id="double-backspace-undo"></a>
## Deliberate Double-Backspace Undo & Suggested Dictionary Words

A fast typist often presses a single Backspace subconsciously to delete a trailing space. Therefore, the first Backspace after an autocorrection is always a normal edit (deleting only the delimiter).

Pressing Backspace a second consecutive time triggers TransactionLedger.consume_for_reversal(), restoring your exact original token ('received' -> 'recieved') and arming a one-shot suppression for that token instance.

When you undo a correction and then finish the word exactly as you typed it (a space, Enter or punctuation), Typen takes that as meaning it: a word that is not already in the dictionary ('Chiamaka', 'innit') is learned and not corrected again. A real dictionary word that you restored is only remembered for that surrounding word, so a slip like 'then' / 'than' keeps being corrected elsewhere. If you keep editing the restored word instead, nothing is learned. Ignoring an underlined spelling with **Delete** learns the word the same way. How many undos it takes is set under Dictionary -> Add it automatically after (one by default; Never only collects the words in the Suggested list there, for you to add or dismiss).

<a id="suggestions-and-underlines"></a>
## Inline Suggestions, Doubtful-Word Underlines & Context

Suggestions appear by default as a small pill just ahead of the caret that stays within about two inches and moves aside instead of covering the text you are typing. In-line ghost text at the caret is available under Corrections -> Display style; it stays in-line from one suggestion to the next and uses the pill where the app does not expose an exact caret. Each style has its own horizontal placement setting. A word you have finished is never stretched into a rarer one or a proper noun ('was' does not become 'Washington'), and a suggestion only starts with a capital letter when the sentence really is starting. Predictions learn from what you write: a word or phrase you use often after another ('thanks mate', 'talk soon') is offered ahead of the general one after a couple of uses, and a phrase that starts with your own habit is never stretched with words you do not write. When a suggestion is too long for the pill, what you typed is shortened with an ellipsis ('…items are -> is') and the suggestion stays whole. Accept with **Tab**. A quick double space (which still gives a full stop when no suggestion is showing) or Right Arrow can be added under Corrections -> Accept suggestion with, and the suggestion's size and opacity can be set there too.

When Typen is not sure enough to change a word on its own, it leaves your text alone and underlines the word with a thin red wavy line, but only where the app exposes the exact position of the word. The underline never takes clicks. **Right-click** the word and a pill with the suggestion appears above it: **Tab** applies it, **Delete** ignores it for good, and Esc or a click elsewhere dismisses it. Nothing happens on hover, and the app's own right-click menu is left alone: the pill goes above the word when that menu opens downward and below it when the menu opens upward. Grammar and missing-word findings from the sentence checker are flagged the same way, but only when the checker swapped a small word (is / are, their / there, a / an), added one, or changed a word into another form of itself; a change of wording or style is never underlined. A change only the on-device grammar model or the accuracy boost suggests (not the built-in grammar rules) is underlined only when the grammar model, scoring that one change on its own, clearly prefers it. A repeated or unneeded word ('it is is', 'more better') is underlined with an offer to remove it, and 'datas' / 'informations' with 'data' / 'information'. The last word of a sentence still being typed waits for the next word. Every re-check after a pause can take an underline back: if new words make the sentence correct, the underline (and its pill) goes away. A spelling is underlined only when it looks like a slip of the keys (one or two letters off, same first letter), never a word that is merely unfamiliar, a real dictionary word, a capitalised word in the middle of a sentence (usually a name) or a word you have typed more than once. The right-click works even while the app's own menu is open: Typen closes that menu when you accept or ignore the suggestion. The live demo on this site underlines and offers suggestions the same way. Turn the underlines off under Corrections -> Underline doubtful words.

Real-word and confusion checks now look at up to four words before the word you just typed (and the next word on the retroactive pass), so 'they all were' or 'better by a lot than' are resolved correctly. Undoing a real-word correction, or ignoring an underlined grammar suggestion, is remembered for that surrounding word only; the same correction keeps working elsewhere.

---

*Part of the [Typen Documentation](https://github.com/TypenApp/docs) · [Read on the web](https://typen.org/docs/core-engine) · [TypenApp on GitHub](https://github.com/TypenApp)*
