# Productivity: Snippets, Domain Packs, Read Aloud & App Profiles

> **Features** · 6 min read  
> Expand text snippets with dynamic date/time macros, enable the 14 specialised domain vocabulary packs, have any text read aloud, and tailor typing behaviour per application.

## Contents

1. [Text Expansion Snippets & Dynamic Macros](#snippet-engine)
2. [14 Bundled Domain Vocabulary Packs](#domain-vocabulary-packs)
3. [Read Aloud](#read-aloud)
4. [Per-Application Typing Profiles](#app-profiles)

---

<a id="snippet-engine"></a>
## Text Expansion Snippets & Dynamic Macros

SnippetEngine (src/typen/productivity/snippet_engine.py) expands a trigger only when it is typed with the snippet prefix (`;` by default, or `@@` / `//` in Settings). A snippet saved as `addr` expands when you type `;addr`; typing plain `addr` always stays a normal word, so assigning a shortcut never takes a word away from you. Triggers are stored without the prefix, so changing the prefix keeps every snippet working.

Expansions support automatic UTC/local template interpolation via {{date}} and {{time}}.

**Example Snippet Definitions**

```json
[
  {
    "trigger": "sig",
    "expansion": "Best regards,
the Typen team",
    "description": "Standard email sign-off (type ;sig)"
  },
  {
    "trigger": "stamp",
    "expansion": "Reviewed on {{date}} at {{time}} UTC",
    "description": "Audit timestamp macro (type ;stamp)"
  }
]
```

<a id="domain-vocabulary-packs"></a>
## 14 Bundled Domain Vocabulary Packs

Domain packs overlay several hundred specialist words, correctly cased names and a direct-typo table each onto the active ResourceBundle without bloating baseline memory. Names that are also everyday words ('signal', 'slack', 'word') are only capitalised when the context says they are a name, so turning a pack on never makes ordinary sentences look odd.

- programming: Kubernetes, PostgreSQL, idempotency, kubectl, GraphQL, PyTorch.
- medicine: arrhythmia, pharmacokinetics, ophthalmology, cholecystectomy.
- finance: reconciliation, amortisation, EBITDA, fiduciary, derivatives.
- law: jurisprudence, indemnification, affidavit, estoppel, habeas corpus.
- business: deliverables, stakeholder, procurement, HubSpot, OKRs.
- academic: epistemology, historiography, econometrics, longitudinal.
- engineering: torque, cantilever, impedance, thermocouple, SolidWorks.
- science: mitochondria, stoichiometry, chromatography, exoplanet.
- design: kerning, wireframe, affordance, design tokens, InDesign.
- marketing: retargeting, attribution, ROAS, lookalike audiences.
- education: formative, scaffolding, SENCO, EHCP, Ofsted.
- gaming: respawn, cooldown, metroidvania, PlayStation, Valorant.
- uk-public (NHS & UK public sector): safeguarding, commissioning, councillor, DWP, HMRC.
- african-names (Nigerian & African names and places): Chukwuemeka, Oluwaseun, Lagos, Abuja, jollof.

<a id="read-aloud"></a>
## Read Aloud

Select text in any app and press **Ctrl+Alt+S** (change it under General → Shortcuts) to hear it. With nothing selected, Typen reads the whole text field. Press the shortcut again, or Esc, to stop. The tray menu has a **Read aloud** item too; because opening the menu takes focus away from the field, it falls back to whatever text is on the clipboard. Where an app does not expose its text to accessibility tools (some browsers and games), the shortcut falls back to copying the selection and restoring your clipboard afterwards.

The Kokoro model is released from memory after five idle minutes. Password fields are never read. Two voices are available, both entirely on this computer, and playback starts without clipping the first word:

- **Kokoro** (recommended): the open-weight Kokoro-82M neural voice, about 115 MB, downloaded from General → Read aloud and verified against pinned SHA-256 hashes. Auto picks a British voice for British, Australian and similar English variants and an American voice otherwise; the download includes four starter voices (Sarah and Puck, American; Isabella and Daniel, British), and any other English voice can be added one at a time. Star voices under All voices to put them in the Voice row; Auto uses Sarah, or Isabella for British English. Needs the optional speech runtime (`pip install typen[speech]`; bundled in the desktop builds).
- **System voice**: Windows SAPI, macOS `say` or Linux `spd-say` / `espeak-ng`. Works with no download and is the automatic fallback.

<a id="app-profiles"></a>
## Per-Application Typing Profiles

ApplicationProfileManager automatically adapts correction behaviour when you switch windows. For example, in Visual Studio Code (code.exe), punctuation assistance, double-space periods, and auto-capitalisation are disabled while the 'programming' domain pack is active. In Microsoft Word (winword.exe), Typen leaves punctuation to Word's own AutoCorrect and enables the 'business' + 'academic' packs.

---

*Part of the [Typen Documentation](https://github.com/TypenApp/docs) · [Read on the web](https://typen.org/docs/productivity) · [TypenApp on GitHub](https://github.com/TypenApp)*
