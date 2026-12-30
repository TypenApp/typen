"use client";

import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";

/**
 * Live demo.
 *
 * Nothing here simulates typen. Every keystroke goes to the real engine
 * (the same InputSessionManager + TypenEngine the desktop daemon runs),
 * hosted as a Python function at /api/demo, and the engine's replacement plan
 * is applied to the textarea exactly as the OS injector would apply it.
 *
 * The function is serverless, so a request may land on an instance that has
 * never seen this session or holds an older copy of it. Every request is
 * numbered and carries the text before the caret and the visitor's dictionary
 * words, so any instance can rebuild the session without re-correcting anything.
 *
 * Requests are batched: keys typed while a request is in flight are sent
 * together in the next one, and a paste or sample is a single request. The
 * engine answers with one result per key. This keeps the demo quick at a few
 * hundred milliseconds of round trip, and it keeps a fast typist from looking
 * like a flood to Vercel's automatic DDoS mitigation, which otherwise answers
 * `fetch` with a JavaScript challenge page (HTTP 403, `X-Vercel-Mitigated:
 * challenge`) that only a full page load can pass. When that happens anyway we
 * keep what was typed, say so, and offer a reload that restores the draft.
 */

type Mode = "connecting" | "live" | "offline" | "checkpoint";

interface PendingKey {
  key_name: string;
  char: string;
  /** performance.now() when the key was pressed: lets the engine time the double-Backspace gesture. */
  t: number;
  /** The suggestion the visitor accepted with this Tab. */
  accept?: EnginePrediction;
}

class CheckpointError extends Error {
  constructor() {
    super("security checkpoint");
  }
}

const DRAFT_KEY = "typen-demo-draft";

interface LogEntry {
  id: number;
  kind: "FIXED" | "UNDO" | "DICT" | "INFO" | "ERROR";
  message: string;
}

interface EnginePlan {
  backspaces_to_send: number;
  text_to_inject: string;
  original_full: string;
  target_full: string;
}

interface EnginePrediction {
  mode: string;
  display_text: string;
  full_word: string;
}

/** A word Typen is unsure about: underlined, with its suggestion on right-click (as in the app). */
interface EngineIssue {
  id: number;
  word: string;
  suggestion: string;
  kind: string;
  /** The word typed just before it (lower case), to tell repeats apart. */
  before: string;
}

interface IssuePill {
  issue: EngineIssue;
  left: number;
  top: number;
}

const WORD_RE = /[A-Za-z][A-Za-z'\u2019-]*/g;

/** The latest whole-word occurrence of the issue's word whose preceding word matches, or null once it is gone. */
function locateIssue(text: string, issue: EngineIssue): { start: number; end: number } | null {
  const tokens = Array.from(text.matchAll(WORD_RE));
  const target = issue.word.toLowerCase();
  for (let i = tokens.length - 1; i >= 0; i--) {
    const t = tokens[i];
    if (t[0].toLowerCase() !== target) continue;
    const prev = i > 0 ? tokens[i - 1][0].toLowerCase() : "";
    if (issue.before && prev !== issue.before) continue;
    const start = t.index ?? 0;
    return { start, end: start + t[0].length };
  }
  return null;
}

interface EngineResponse {
  action: string;
  plan: EnginePlan | null;
  reason: string | null;
  reverted_word: string | null;
  latency_ms: number;
  prediction?: EnginePrediction | null;
  issues?: EngineIssue[];
  session_new?: boolean;
}

interface BatchResponse extends EngineResponse {
  results?: EngineResponse[];
}

interface Health {
  ok: boolean;
  version: string;
  lexicon_version: string;
  word_count: number;
}

interface Dictionary {
  words: string[];
  suggested: Array<{ word: string; corrected_to?: string | null }>;
}

const API = "/api/demo";
const SAMPLES: Array<{ label: string; text: string }> = [
  { label: "i recieved your mesage", text: "i recieved your mesage. its still not woking propaly. " },
  { label: "your welcome", text: "your welcome. raw eggs is best. " },
  { label: "dontknow thecat", text: "i dontknow why thecat is on myhouse. " },
  { label: "dont forget teh milk", text: "dont forget teh milk ,and the braed. " },
  { label: ";sig", text: ";sig " },
];
const MAX_PASTE = 300;
const MAX_BATCH = 300;
const PRIME_TAIL = 600;
/** Distance from the caret to the visible edge of the pill, as in the desktop app. */
const PILL_GAP = 10;

const sleep = (ms: number) => new Promise<void>((resolve) => setTimeout(resolve, ms));

function newSessionId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return "web-" + crypto.randomUUID().replace(/-/g, "").slice(0, 24);
  }
  return "web-" + Math.random().toString(36).slice(2, 14) + Date.now().toString(36);
}

/** Remove `n` characters (code points, as the engine counts them) from the end of `text`. */
function dropTail(text: string, n: number): string {
  let end = text.length;
  for (let i = 0; i < n && end > 0; i++) {
    const code = text.charCodeAt(end - 1);
    end -= code >= 0xdc00 && code <= 0xdfff && end > 1 ? 2 : 1;
  }
  return text.slice(0, end);
}

/** What a key does to the text before the caret when the engine leaves it alone. */
function typeKey(before: string, key: PendingKey): string {
  if (key.key_name === "Backspace") return dropTail(before, 1);
  if (key.key_name === "Tab") return before;
  return before + key.char;
}

function keyFor(ch: string, t: number): PendingKey {
  return { key_name: ch === " " ? "Space" : ch === "\n" ? "Return" : ch, char: ch, t };
}

function primeTail(before: string): string {
  if (before.length <= PRIME_TAIL) return before;
  const text = before.slice(-PRIME_TAIL);
  const cut = text.indexOf(" ");
  return cut >= 0 ? text.slice(cut + 1) : text;
}

/** Whether a suggestion still fits the text it would follow. */
function fitsText(pred: EnginePrediction, before: string): boolean {
  if (!pred.display_text) return false;
  if (pred.mode === "SUFFIX") {
    const typed = pred.full_word.slice(0, pred.full_word.length - pred.display_text.length);
    return typed.length > 0 && before.toLowerCase().endsWith(typed.toLowerCase());
  }
  if (pred.mode === "NEXT_WORD") return before.endsWith(" ");
  return false;
}

/**
 * The one authoritative copy of the field.
 * `before` is the text ahead of the caret that the engine has answered for,
 * `keys` are keys typed since whose answers are still to come,
 * and `after` is the text behind the caret.
 */
interface Doc {
  before: string;
  keys: PendingKey[];
  after: string;
  /** Bumped whenever the visitor moves the caret or edits outside the engine. */
  epoch: number;
  /** The engine must rebuild from `before` ahead of the next keys. */
  resync: boolean;
}

function ahead(doc: Doc): string {
  return doc.keys.reduce(typeKey, doc.before);
}

export function InteractiveSandbox() {
  const [mode, setMode] = useState<Mode>("connecting");
  const [health, setHealth] = useState<Health | null>(null);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const [latency, setLatency] = useState<number | null>(null);
  const [dictionary, setDictionary] = useState<Dictionary>({ words: [], suggested: [] });
  const [newWord, setNewWord] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [editorText, setEditorText] = useState("");
  const [suggestion, setSuggestion] = useState<EnginePrediction | null>(null);
  const [suggestionAt, setSuggestionAt] = useState<{ left: number; top: number } | null>(null);
  const [issues, setIssues] = useState<EngineIssue[]>([]);
  const [pill, setPill] = useState<IssuePill | null>(null);

  const editorRef = useRef<HTMLTextAreaElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const mirrorRef = useRef<HTMLDivElement>(null);
  const caretRef = useRef<HTMLSpanElement>(null);
  const suggestionRef = useRef<HTMLButtonElement>(null);
  const sessionRef = useRef<string>("");
  const wordsRef = useRef<string[]>([]);
  const queueRef = useRef<Promise<void>>(Promise.resolve());
  const docRef = useRef<Doc>({ before: "", keys: [], after: "", epoch: 0, resync: false });
  const flushQueuedRef = useRef(false);
  const draftRef = useRef("");
  const shownRef = useRef<EnginePrediction | null>(null);
  const seqRef = useRef(0);
  const busyRef = useRef(false);
  const liveRef = useRef(false);
  const composingRef = useRef<Promise<void> | null>(null);
  const endComposeRef = useRef<(() => void) | null>(null);
  const selectionRef = useRef<{ start: number; end: number; type: string } | null>(null);
  /** `t` of the last key sent to the engine: a fresh instance needs it to time a double Space across batches. */
  const lastKeyTRef = useRef<number | null>(null);

  const pushLog = useCallback((kind: LogEntry["kind"], message: string) => {
    setLogs((prev) => [{ id: Date.now() + Math.random(), kind, message }, ...prev.slice(0, 9)]);
  }, []);

  // --- transport ---------------------------------------------------------------
  const call = useCallback(async <T,>(route: string, body?: object): Promise<T> => {
    const res = await fetch(`${API}/${route}`, {
      method: body === undefined ? "GET" : "POST",
      headers: { "Content-Type": "application/json", "X-Session-Id": sessionRef.current },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
    const mitigated = res.headers.get("x-vercel-mitigated");
    const isJson = (res.headers.get("content-type") ?? "").includes("json");
    if (mitigated || (res.status === 403 && !isJson)) throw new CheckpointError();
    if (!res.ok) {
      const err = new Error(`engine ${res.status}`) as Error & { status?: number };
      err.status = res.status;
      throw err;
    }
    return (await res.json()) as T;
  }, []);

  /** Numbering and language sent with every request that changes the typing session. */
  const stamp = () => ({ seq: ++seqRef.current, locale: navigator.language || "en-GB" });

  /** Context any serverless instance needs to rebuild this session. */
  const primingContext = () => ({
    ...stamp(),
    text: primeTail(docRef.current.before),
    words: wordsRef.current.slice(0, 64),
    prev_t: lastKeyTRef.current ?? undefined,
  });

  const enqueue = useCallback(
    (task: () => Promise<void>) => {
      queueRef.current = queueRef.current.then(task).catch((err: unknown) => {
        if (err instanceof CheckpointError) {
          const doc = docRef.current;
          draftRef.current = ahead(doc) + doc.after; // the panel replaces the field
          liveRef.current = false;
          setMode("checkpoint");
          return;
        }
        const status = (err as { status?: number })?.status;
        if (status === undefined || status >= 500) {
          const doc = docRef.current;
          draftRef.current = ahead(doc) + doc.after;
          liveRef.current = false;
          setMode("offline");
        } else {
          pushLog("ERROR", String((err as Error)?.message ?? err));
        }
      });
      return queueRef.current;
    },
    [pushLog],
  );

  const setDict = useCallback((d: Dictionary) => {
    wordsRef.current = d.words;
    setDictionary(d);
  }, []);

  const loadDictionary = useCallback(async () => {
    setDict(await call<Dictionary>("dictionary"));
  }, [call, setDict]);

  // --- the field -----------------------------------------------------------------
  const showSuggestion = (pred: EnginePrediction | null) => {
    shownRef.current = pred;
    setSuggestion(pred);
  };

  /** Put the authoritative text on screen, with the caret where the engine is working. */
  const render = () => {
    const doc = docRef.current;
    const head = ahead(doc);
    const value = head + doc.after;
    const ed = editorRef.current;
    if (ed && !composingRef.current) {
      if (ed.value !== value) {
        const scroll = ed.scrollTop;
        ed.value = value;
        ed.scrollTop = scroll;
      }
      if (ed.selectionStart !== head.length || ed.selectionEnd !== head.length) {
        ed.setSelectionRange(head.length, head.length);
      }
      if (!doc.after && doc.keys.length > 0) ed.scrollTop = ed.scrollHeight;
    }
    setEditorText(value);
  };

  /** Start again from `value` with the caret at `caret`; answers still on their way are dropped. */
  const rebase = (value: string, caret: number) => {
    const doc = docRef.current;
    doc.before = value.slice(0, caret);
    doc.after = value.slice(caret);
    doc.keys = [];
    doc.epoch += 1;
    doc.resync = true;
    lastKeyTRef.current = null;
    showSuggestion(null);
    setEditorText(value);
  };

  /** Notice a caret the visitor moved since the last edit. */
  const checkCaret = () => {
    const ed = editorRef.current;
    if (!ed || busyRef.current || composingRef.current) return;
    const doc = docRef.current;
    const head = ahead(doc);
    if (ed.value !== head + doc.after) return;
    if (ed.selectionStart !== head.length || ed.selectionEnd !== head.length) {
      rebase(ed.value, ed.selectionStart);
    }
  };

  // --- connect -----------------------------------------------------------------
  useEffect(() => {
    sessionRef.current = newSessionId();
    seqRef.current = 0;
    let cancelled = false;
    setMode("connecting");
    (async () => {
      try {
        const h = await call<Health>("health");
        if (cancelled) return;
        setHealth(h);
        await call("reset", stamp());
        // A draft saved before a checkpoint reload: put it back and let the
        // engine prime from it, so the visitor continues where they were.
        let draft = draftRef.current;
        draftRef.current = "";
        try {
          draft = draft || (sessionStorage.getItem(DRAFT_KEY) ?? "");
          sessionStorage.removeItem(DRAFT_KEY);
        } catch {
          /* storage unavailable */
        }
        const doc = docRef.current;
        doc.before = draft;
        doc.after = "";
        doc.keys = [];
        doc.epoch += 1;
        doc.resync = draft.length > 0;
        lastKeyTRef.current = null;
        await loadDictionary();
        if (cancelled) return;
        liveRef.current = true;
        setMode("live");
        render();
        pushLog("INFO", `Engine ${h.version} · lexicon ${h.lexicon_version} · ${h.word_count.toLocaleString()} words.`);
        if (draft) pushLog("INFO", "Draft restored.");
      } catch (err) {
        if (!cancelled) setMode(err instanceof CheckpointError ? "checkpoint" : "offline");
      }
    })();
    return () => {
      cancelled = true;
      liveRef.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attempt, call, loadDictionary, pushLog]);

  // --- engine results ---------------------------------------------------------------
  /** Apply one engine answer to the text ahead of the caret. */
  const settle = (key: PendingKey, data: EngineResponse | undefined): boolean => {
    const doc = docRef.current;
    if (!data || data.action !== "SUPPRESS_AND_INJECT") {
      doc.before = typeKey(doc.before, key);
      return false;
    }
    const plan = data.plan;
    if (!plan) return false;
    doc.before = dropTail(doc.before, plan.backspaces_to_send) + plan.text_to_inject;
    if (data.reverted_word) {
      pushLog("UNDO", `Kept "${data.reverted_word}" — added to suggestions.`);
      return true;
    }
    if (data.reason?.startsWith("AUTO_SPACE_")) return false;
    const why = (data.reason ?? "auto").toLowerCase().replace(/_/g, " ");
    // Punctuation fixes are mostly spaces; show them rather than trimming them away.
    const show = (s: string) => s.trim() || s.replace(/ /g, "␣");
    pushLog("FIXED", `${show(plan.original_full)} → ${show(plan.target_full)}  (${why}, ${data.latency_ms.toFixed(1)} ms)`);
    return false;
  };

  const request = async (keys: PendingKey[]): Promise<BatchResponse> => {
    const doc = docRef.current;
    const body = { keys, compact: true, resync: doc.resync, ...primingContext() };
    doc.resync = false;
    try {
      return await call<BatchResponse>("key", body);
    } catch (err) {
      doc.resync = true;
      throw err;
    } finally {
      lastKeyTRef.current = keys[keys.length - 1].t;
    }
  };

  const finish = (data: BatchResponse) => {
    const doc = docRef.current;
    if (data.issues !== undefined) setIssues(data.issues);
    const pred = data.prediction ?? null;
    const ed = editorRef.current;
    const ready =
      pred !== null &&
      doc.keys.length === 0 &&
      doc.after === "" &&
      !doc.resync &&
      ed !== null &&
      document.activeElement === ed &&
      ed.selectionStart === ed.selectionEnd &&
      fitsText(pred, doc.before);
    showSuggestion(ready ? pred : null);
  };

  /** Everything typed since the last request goes out as one batch. */
  const flushKeys = async () => {
    flushQueuedRef.current = false;
    const doc = docRef.current;
    if (doc.keys.length === 0) return;
    const epoch = doc.epoch;
    const keys = doc.keys.slice(0, MAX_BATCH);
    let data: BatchResponse;
    try {
      data = await request(keys);
    } catch (err) {
      // Whatever went wrong, the visitor's keystrokes must not vanish.
      if (doc.epoch === epoch) {
        doc.before = ahead(doc);
        doc.keys = [];
      }
      throw err;
    }
    if (composingRef.current) await composingRef.current;
    if (doc.epoch !== epoch) return;
    checkCaret();
    if (doc.epoch !== epoch) return;
    const results = data.results ?? [data];
    let reverted = false;
    keys.forEach((key, i) => {
      if (settle(key, results[i])) reverted = true;
    });
    doc.keys = doc.keys.slice(keys.length);
    render();
    finish(data);
    setLatency(results.reduce((max, r) => Math.max(max, r.latency_ms), 0));
    if (doc.keys.length > 0) scheduleFlush();
    if (reverted) await loadDictionary();
  };

  const scheduleFlush = () => {
    if (flushQueuedRef.current) return;
    flushQueuedRef.current = true;
    enqueue(flushKeys);
  };

  const addKeys = (keys: PendingKey[]) => {
    if (keys.length === 0) return;
    docRef.current.keys.push(...keys);
    showSuggestion(null);
    render();
    scheduleFlush();
  };

  /** Turn whatever the browser just did to the field into engine keys. */
  const reconcile = () => {
    const ed = editorRef.current;
    if (!ed || !liveRef.current) return;
    const doc = docRef.current;
    const head = ahead(doc);
    const prev = head + doc.after;
    const next = ed.value;
    const sel = selectionRef.current ?? { start: head.length, end: head.length, type: "" };
    selectionRef.current = null;
    if (busyRef.current) {
      render();
      return;
    }
    if (next === prev) return;
    const now = performance.now();
    const caret = ed.selectionStart;

    if (sel.type.startsWith("history") || sel.type === "deleteByCut" || sel.type === "deleteContentForward") {
      rebase(next, caret);
      return;
    }

    if (sel.start !== sel.end) {
      // Typing over a selection replaces it.
      const left = prev.slice(0, sel.start);
      const right = prev.slice(sel.end);
      rebase(left + right, left.length);
      if (next.startsWith(left) && next.endsWith(right) && next.length >= left.length + right.length) {
        const inserted = next.slice(left.length, next.length - right.length);
        addKeys(Array.from(inserted).map((ch) => keyFor(ch, now)));
      } else {
        rebase(next, caret);
      }
      return;
    }

    if (sel.start !== head.length) rebase(prev, sel.start);
    const left = ahead(doc);
    const right = doc.after;
    if (next.endsWith(right) && next.length >= right.length) {
      const newLeft = next.slice(0, next.length - right.length);
      if (newLeft.startsWith(left)) {
        addKeys(Array.from(newLeft.slice(left.length)).map((ch) => keyFor(ch, now)));
        return;
      }
      if (left.startsWith(newLeft)) {
        const removed = Array.from(left.slice(newLeft.length)).length;
        if (removed === 1) {
          addKeys([{ key_name: "Backspace", char: "", t: now }]);
          return;
        }
      }
    }
    rebase(next, caret);
  };

  // Native listeners see every kind of input, including phone keyboards.
  const handlers = useRef({ reconcile, checkCaret });
  handlers.current = { reconcile, checkCaret };
  useEffect(() => {
    const ed = editorRef.current;
    if (!ed || mode !== "live") return;
    const onBeforeInput = (e: Event) => {
      if (composingRef.current) return;
      selectionRef.current = { start: ed.selectionStart, end: ed.selectionEnd, type: (e as InputEvent).inputType ?? "" };
    };
    const onInput = () => {
      if (!composingRef.current) handlers.current.reconcile();
    };
    const onComposeStart = () => {
      selectionRef.current = { start: ed.selectionStart, end: ed.selectionEnd, type: "insertCompositionText" };
      composingRef.current = new Promise<void>((resolve) => {
        endComposeRef.current = resolve;
      });
    };
    const onComposeEnd = () => {
      const done = endComposeRef.current;
      composingRef.current = null;
      endComposeRef.current = null;
      handlers.current.reconcile();
      done?.();
    };
    const onSelection = () => {
      if (document.activeElement === ed) handlers.current.checkCaret();
    };
    ed.addEventListener("beforeinput", onBeforeInput);
    ed.addEventListener("input", onInput);
    ed.addEventListener("compositionstart", onComposeStart);
    ed.addEventListener("compositionend", onComposeEnd);
    document.addEventListener("selectionchange", onSelection);
    return () => {
      ed.removeEventListener("beforeinput", onBeforeInput);
      ed.removeEventListener("input", onInput);
      ed.removeEventListener("compositionstart", onComposeStart);
      ed.removeEventListener("compositionend", onComposeEnd);
      document.removeEventListener("selectionchange", onSelection);
      endComposeRef.current?.();
      composingRef.current = null;
    };
  }, [mode]);

  // --- flagged words: underline, right-click, suggestion pill ----------------------
  /** Words still present in the field, with where they are, in text order. */
  const located = issues
    .map((issue) => ({ issue, span: locateIssue(editorText, issue) }))
    .filter((x): x is { issue: EngineIssue; span: { start: number; end: number } } => x.span !== null)
    .sort((a, b) => a.span.start - b.span.start)
    .filter((x, i, all) => i === 0 || x.span.start >= all[i - 1].span.end);

  const applyIssue = (issue: EngineIssue) => {
    setPill(null);
    const doc = docRef.current;
    const head = ahead(doc);
    const value = head + doc.after;
    const span = locateIssue(value, issue);
    if (!span) return;
    const delta = issue.suggestion.length - (span.end - span.start);
    const next = value.slice(0, span.start) + issue.suggestion + value.slice(span.end);
    const caret = head.length >= span.end ? head.length + delta : Math.min(head.length, span.start);
    rebase(next, caret);
    editorRef.current?.focus();
    render();
    setIssues((prev) => prev.filter((i) => i.id !== issue.id));
    pushLog("FIXED", `${issue.word} → ${issue.suggestion}  (${issue.kind}, applied from the underline)`);
  };

  const ignoreIssue = (issue: EngineIssue) => {
    setPill(null);
    setIssues((prev) => prev.filter((i) => i.id !== issue.id));
    pushLog("INFO", `"${issue.word}" ignored — it will not be underlined again.`);
    editorRef.current?.focus();
    enqueue(async () => {
      await call("issue/ignore", { id: issue.id });
    });
  };

  /** Right-click on an underlined word shows its suggestion; anywhere else the browser's own menu opens. */
  const onContextMenu = (e: React.MouseEvent<HTMLTextAreaElement>) => {
    const mirror = mirrorRef.current;
    const frame = frameRef.current;
    if (mode !== "live" || !mirror || !frame) return;
    const pad = 4;
    for (const el of Array.from(mirror.querySelectorAll<HTMLElement>("[data-issue]"))) {
      const rects = Array.from(el.getClientRects());
      const hit = rects.find(
        (r) => e.clientX >= r.left - pad && e.clientX <= r.right + pad && e.clientY >= r.top - pad && e.clientY <= r.bottom + pad,
      );
      const issue = located.find((x) => String(x.issue.id) === el.dataset.issue)?.issue;
      if (!hit || !issue) continue;
      e.preventDefault();
      const box = frame.getBoundingClientRect();
      const first = rects[0];
      const above = first.top - box.top - 40;
      setPill({
        issue,
        left: Math.max(0, Math.min(first.left - box.left, box.width - 190)),
        top: above >= 0 ? above : first.bottom - box.top + 8,
      });
      return;
    }
    setPill(null);
  };

  // --- overlay placement -------------------------------------------------------------
  const placeOverlay = useCallback(() => {
    const ed = editorRef.current;
    const mirror = mirrorRef.current;
    const frame = frameRef.current;
    if (!ed || !mirror || !frame) return;
    const bar = ed.offsetWidth - ed.clientWidth - 2;
    mirror.style.paddingRight = `${16 + Math.max(0, bar)}px`;
    mirror.scrollTop = ed.scrollTop;
    const caret = caretRef.current;
    const chip = suggestionRef.current;
    if (!caret || !chip) return;
    const c = caret.getBoundingClientRect();
    const box = frame.getBoundingClientRect();
    const w = chip.offsetWidth;
    const h = chip.offsetHeight;
    const x = c.left - box.left;
    const y = c.top - box.top;
    const lineH = c.height || 20;
    let left = x + PILL_GAP;
    let top = y + (lineH - h) / 2;
    if (left + w > box.width - 6) {
      left = Math.max(6, Math.min(x, box.width - w - 6));
      top = y + lineH + 4;
      if (top + h > box.height - 4) top = y - h - 4;
    }
    setSuggestionAt((old) => (old && old.left === left && old.top === top ? old : { left, top }));
  }, []);

  useLayoutEffect(() => {
    placeOverlay();
  }, [placeOverlay, editorText, suggestion, issues]);

  useEffect(() => {
    const frame = frameRef.current;
    if (!frame || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(placeOverlay);
    ro.observe(frame);
    return () => ro.disconnect();
  }, [placeOverlay, mode]);

  const acceptSuggestion = () => {
    const pred = shownRef.current;
    if (!pred) return;
    addKeys([{ key_name: "Tab", char: "\t", t: performance.now(), accept: pred }]);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (mode !== "live" || busy) {
      if (busy) e.preventDefault();
      return;
    }
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    // A suggestion pill is up (after a right-click on an underlined word): Tab takes it, Delete
    // ignores the word, anything else just dismisses it.
    if (pill) {
      if (!e.shiftKey && e.key === "Tab") {
        e.preventDefault();
        applyIssue(pill.issue);
        return;
      }
      if (e.key === "Delete") {
        e.preventDefault();
        ignoreIssue(pill.issue);
        return;
      }
      setPill(null);
      if (e.key === "Escape") return;
    }
    if (!e.shiftKey && e.key === "Tab" && shownRef.current) {
      e.preventDefault();
      acceptSuggestion();
    }
  };

  const setWorking = (on: boolean) => {
    busyRef.current = on;
    setBusy(on);
  };

  /**
   * Send a whole text through the engine as one batch. With `animate`, replay the answer at a
   * typewriter cadence so the visitor sees each typo typed and then repaired.
   */
  const typeThroughEngine = async (text: string, animate: boolean) => {
    const doc = docRef.current;
    const chars = Array.from(text);
    const now = performance.now();
    // A steady 25 keys/s ending now, so timing-based gestures behave as if typed.
    const keys = chars.map((ch, i) => keyFor(ch, now - (chars.length - 1 - i) * 40));
    let data: BatchResponse;
    try {
      data = await request(keys);
    } catch (err) {
      doc.before += text;
      render();
      throw err;
    }
    const results = data.results ?? [data];
    let reverted = false;
    const calm = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    for (let i = 0; i < keys.length; i++) {
      const r = results[i];
      const correcting = r !== undefined && r.action === "SUPPRESS_AND_INJECT" && r.plan !== null;
      if (animate && !calm && correcting) await sleep(60);
      if (settle(keys[i], r)) reverted = true;
      if (animate && !calm) {
        render();
        const ch = keys[i].char;
        const jitter = ((i * 17) % 7) - 3;
        await sleep((correcting ? 30 : ch === "." || ch === "," ? 36 : ch === " " ? 22 : 16) + jitter);
      }
    }
    render();
    finish(data);
    setLatency(results.reduce((max, r) => Math.max(max, r.latency_ms), 0));
    if (reverted) await loadDictionary();
  };

  const onPaste = (e: React.ClipboardEvent<HTMLTextAreaElement>) => {
    if (mode !== "live") return;
    e.preventDefault();
    if (busyRef.current) return;
    const text = e.clipboardData.getData("text").replace(/\r\n?/g, "\n").slice(0, MAX_PASTE);
    if (!text) return;
    const ed = e.currentTarget;
    const start = ed.selectionStart;
    const end = ed.selectionEnd;
    checkCaret();
    if (start !== end) rebase(ed.value.slice(0, start) + ed.value.slice(end), start);
    render();
    showSuggestion(null);
    setWorking(true);
    enqueue(() => typeThroughEngine(text, false)).finally(() => setWorking(false));
  };

  const resetField = async () => {
    const doc = docRef.current;
    doc.before = "";
    doc.after = "";
    doc.keys = [];
    doc.epoch += 1;
    doc.resync = false;
    lastKeyTRef.current = null;
    showSuggestion(null);
    setIssues([]);
    setPill(null);
    render();
    await call("reset", stamp());
  };

  const runSample = (sample: string) => {
    if (mode !== "live" || busyRef.current) return;
    setWorking(true);
    enqueue(async () => {
      await resetField();
      editorRef.current?.focus();
      await typeThroughEngine(sample, true);
    }).finally(() => setWorking(false));
  };

  const clear = () =>
    enqueue(async () => {
      await resetField();
      editorRef.current?.focus();
    });

  const dictionaryAction = (action: "add" | "delete" | "dismiss", word: string) =>
    enqueue(async () => {
      setDict(await call<Dictionary>(`dictionary/${action}`, { word, words: wordsRef.current }));
      if (action === "add") pushLog("DICT", `"${word}" added — accepted as typed from now on.`);
      if (action === "delete") pushLog("DICT", `"${word}" removed — corrected again.`);
    });

  const addWord = () => {
    const w = newWord.trim();
    if (!w || w.includes(" ")) return;
    setNewWord("");
    dictionaryAction("add", w);
  };

  // --- render ------------------------------------------------------------------
  const dot =
    mode === "live" ? "bg-emerald-400" : mode === "connecting" ? "animate-pulse bg-ink-faint" : "bg-proof";
  const statusText =
    mode === "live" && health
      ? `Live · engine ${health.version}${latency !== null ? ` · ${latency.toFixed(1)} ms` : ""}`
      : mode === "connecting"
        ? "Waking the engine…"
        : mode === "checkpoint"
          ? "Paused by a security checkpoint"
          : "Engine unreachable";

  const reloadKeepingDraft = () => {
    try {
      const text = draftRef.current || (editorRef.current?.value ?? "");
      if (text) sessionStorage.setItem(DRAFT_KEY, text);
    } catch {
      /* storage unavailable */
    }
    window.location.reload();
  };

  return (
    <div className="card overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-3">
        <p className="text-sm text-ink-muted">
          Type below. Corrections land on <kbd className="kbd">Space</kbd> or punctuation; press{" "}
          <kbd className="kbd">Tab</kbd> to accept the suggestion in the pill; press{" "}
          <kbd className="kbd">Backspace</kbd> twice right after a correction to undo. A red
          wavy underline marks a word Typen is not sure about: right-click it for the suggestion.
        </p>
        <span className="inline-flex items-center gap-2 font-mono text-[11px] text-ink-faint">
          <span className={`h-1.5 w-1.5 rounded-full ${dot}`} aria-hidden="true" />
          {statusText}
        </span>
      </div>

      {mode === "checkpoint" ? (
        <div className="p-6">
          <p className="text-sm text-ink">The host paused the demo for a security check.</p>
          <p className="mt-2 max-w-prose text-sm text-ink-muted">
            Vercel, which runs the engine function, briefly mistook this typing session for automated
            traffic and is asking for a browser check that only a page load can pass. Nothing you typed
            is lost: reload, and the text comes back with the engine primed from it.
          </p>
          <button type="button" className="btn-primary mt-5" onClick={reloadKeepingDraft}>
            Reload and continue
          </button>
        </div>
      ) : mode === "offline" ? (
        <div className="p-6">
          <p className="text-sm text-ink">The engine function did not answer.</p>
          <p className="mt-2 max-w-prose text-sm text-ink-muted">
            This demo runs the real engine as a serverless function, not a browser imitation, so when
            the function cannot be reached there is nothing honest to show in its place. A cold start
            can take a few seconds on the first visit; try once more.
          </p>
          <button type="button" className="btn-secondary mt-5" onClick={() => setAttempt((n) => n + 1)}>
            Retry
          </button>
        </div>
      ) : (
        <div className="grid gap-6 p-5 sm:p-6 lg:grid-cols-12 lg:gap-8">
          <div className="lg:col-span-8">
            <div className="relative" ref={frameRef}>
              <div
                ref={mirrorRef}
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 overflow-hidden whitespace-pre-wrap break-words rounded border border-transparent p-4 font-mono text-base leading-relaxed sm:text-lg"
              >
                {located.map(({ issue, span }, i) => {
                  const from = i === 0 ? 0 : located[i - 1].span.end;
                  return (
                    <React.Fragment key={issue.id}>
                      <span className="text-transparent">{editorText.slice(from, span.start)}</span>
                      <span
                        data-issue={issue.id}
                        className="text-transparent underline decoration-red-500 decoration-wavy decoration-[1.5px] underline-offset-[3px]"
                      >
                        {editorText.slice(span.start, span.end)}
                      </span>
                    </React.Fragment>
                  );
                })}
                <span className="text-transparent">
                  {editorText.slice(located.length ? located[located.length - 1].span.end : 0)}
                </span>
                <span ref={caretRef} className="text-transparent">{"\u200b"}</span>
              </div>
              {suggestion && (
                <button
                  ref={suggestionRef}
                  type="button"
                  tabIndex={-1}
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={acceptSuggestion}
                  aria-label={`Accept suggestion ${suggestion.display_text}`}
                  className="predict-pill absolute z-20"
                  style={{
                    left: suggestionAt?.left ?? 0,
                    top: suggestionAt?.top ?? 0,
                    visibility: suggestionAt ? "visible" : "hidden",
                  }}
                >
                  <span className="truncate font-semibold">{suggestion.display_text}</span>
                  <span className="predict-key">Tab</span>
                </button>
              )}
              {pill && (
                <div
                  role="dialog"
                  aria-label={`Suggestion for ${pill.issue.word}`}
                  className="absolute z-20 flex items-center gap-2 rounded-full border border-line bg-paper-2 px-3 py-1.5 font-mono text-sm shadow-lg"
                  style={{ left: pill.left, top: pill.top }}
                  onMouseDown={(e) => e.preventDefault()}
                >
                  <button type="button" className="text-ink hover:underline" onClick={() => applyIssue(pill.issue)}>
                    {pill.issue.suggestion}
                  </button>
                  <span className="text-[10px] text-ink-faint">Tab</span>
                  <button
                    type="button"
                    className="text-[10px] text-ink-faint hover:text-ink"
                    onClick={() => ignoreIssue(pill.issue)}
                  >
                    Del · ignore
                  </button>
                </div>
              )}
              <textarea
                ref={editorRef}
                defaultValue=""
                onKeyDown={onKeyDown}
                onPaste={onPaste}
                onMouseDown={(e) => {
                  if (mode === "live" && e.button !== 2) setPill(null);
                }}
                onContextMenu={onContextMenu}
                onScroll={placeOverlay}
                onBlur={() => {
                  setPill(null);
                  showSuggestion(null);
                }}
                rows={7}
                spellCheck={false}
                autoComplete="off"
                autoCorrect="off"
                autoCapitalize="off"
                disabled={mode !== "live"}
                placeholder={mode === "live" ? "dont forget teh milk" : "Connecting…"}
                aria-label="Live demo editor"
                className="field relative z-10 min-h-[11rem] resize-none bg-transparent p-4 font-mono text-base leading-relaxed sm:text-lg"
              />
            </div>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <span className="eyebrow mr-1">Try</span>
              {SAMPLES.map((s) => (
                <button
                  key={s.label}
                  type="button"
                  disabled={mode !== "live" || busy}
                  onClick={() => runSample(s.text)}
                  className="rounded border border-line px-2.5 py-1 font-mono text-xs text-ink-muted transition hover:border-ink-faint hover:text-ink disabled:opacity-50"
                >
                  {s.label}
                </button>
              ))}
              <button
                type="button"
                disabled={mode !== "live" || busy}
                onClick={clear}
                className="btn-ghost h-7 text-xs"
              >
                Clear
              </button>
            </div>

            <ol className="mt-4 max-h-36 space-y-1.5 overflow-y-auto rounded border border-line bg-paper-1/50 p-3 font-mono text-xs text-ink-muted" aria-live="polite">
              {logs.length === 0 && <li className="text-ink-faint">Ready.</li>}
              {logs.map((log) => (
                <li key={log.id} className="flex gap-3">
                  <span
                    className={`w-10 shrink-0 ${
                      log.kind === "ERROR" ? "text-proof" : log.kind === "FIXED" ? "text-proof-strong" : "text-ink-faint"
                    }`}
                  >
                    {log.kind}
                  </span>
                  <span className={log.kind === "ERROR" ? "text-proof-strong" : undefined}>{log.message}</span>
                </li>
              ))}
            </ol>
          </div>

          <aside className="text-sm lg:col-span-4 lg:border-l lg:border-line lg:pl-8">
            <p className="eyebrow">Your words</p>
            <p className="mt-2 text-xs text-ink-faint">Anything here is never corrected. Lives only in this session.</p>
            <div className="mt-3 flex gap-2">
              <input
                type="text"
                value={newWord}
                disabled={mode !== "live"}
                onChange={(e) => setNewWord(e.target.value)}
                onKeyDown={(e) => {
                  e.stopPropagation();
                  if (e.key === "Enter") addWord();
                }}
                placeholder="Add a word"
                aria-label="Add a word to your dictionary"
                className="field h-9 min-w-0 flex-1 text-xs"
              />
              <button type="button" disabled={mode !== "live"} onClick={addWord} className="btn-secondary h-9 px-3 text-xs">
                Add
              </button>
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {dictionary.words.map((word) => (
                <span
                  key={word}
                  className="inline-flex items-center gap-1.5 rounded border border-line px-2 py-0.5 font-mono text-xs text-ink"
                >
                  {word}
                  <button
                    type="button"
                    onClick={() => dictionaryAction("delete", word)}
                    className="text-ink-faint hover:text-ink"
                    aria-label={`Remove ${word}`}
                  >
                    ×
                  </button>
                </span>
              ))}
            </div>

            {dictionary.suggested.length > 0 && (
              <div className="mt-6">
                <p className="eyebrow">Suggested from undo</p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {dictionary.suggested.map((item) => (
                    <span key={item.word} className="inline-flex items-center gap-1">
                      <button
                        type="button"
                        onClick={() => dictionaryAction("add", item.word)}
                        className="rounded border border-dashed border-line-strong px-2 py-0.5 font-mono text-xs text-ink-muted hover:border-ink-faint hover:text-ink"
                        title={item.corrected_to ? `Was corrected to ${item.corrected_to}. Click to keep.` : "Click to keep."}
                      >
                        + {item.word}
                      </button>
                      <button
                        type="button"
                        onClick={() => dictionaryAction("dismiss", item.word)}
                        className="text-xs text-ink-faint hover:text-ink"
                        aria-label={`Dismiss ${item.word}`}
                      >
                        ×
                      </button>
                    </span>
                  ))}
                </div>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
