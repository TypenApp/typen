"""
Engine host for the browser demos.

Both the local `typen-sandbox` server and the website's serverless
function run the *real* engine - the same `InputSessionManager` and
`TypenEngine` the desktop daemon runs - behind a tiny JSON protocol.
This module holds everything that is independent of the HTTP transport:

* `EngineHost`   - loads the language resources once per process, owns the
                   snippet engine and the per-visitor `SessionPool`, and turns
                   (method, route, payload, session id) into (status, JSON).
* `SessionPool`  - isolated per-visitor state (word buffer, undo ledger,
                   custom dictionary in its own SQLite file), LRU + TTL evicted.

Serverless deployments have no instance affinity: a visitor's next keystroke
may reach a process that has never seen them. The `key` request therefore
carries the text already in the field (`text`) and the visitor's custom words
(`words`); when the session is new on this process it is primed from those
first, so corrections keep their context and nothing already typed is touched.

A process may also hold an older copy of a session whose later keys went
elsewhere. The page numbers its requests (`seq`); when a number is missing the
session is rebuilt from the field's text in the same way.
"""

from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from typen import __version__
from typen.ai.local_model_manager import LocalModelManager
from typen.core.engine import TypenEngine
from typen.core.models import CorrectionFeatures
from typen.input.ports import KeyEvent
from typen.input.session_state import EntitlementCheckPort, InputSessionManager
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.preferences import settings_schema
from typen.preferences.sqlite_store import SQLitePreferenceStore
from typen.preferences.system_locale import region_for_locale_tag
from typen.productivity.snippet_engine import SnippetEngine

SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

# The public demo runs the desktop app's defaults, plus one sample snippet.
DEMO_DOMAIN_PACKS: frozenset[str] = frozenset(settings_schema.default_for("enabled_domain_packs"))
DEMO_SNIPPETS: tuple[tuple[str, str], ...] = ((";sig", "Best regards, the Typen team"),)

# Longest field text a `key` request may carry for priming (characters). Priming
# only needs the current sentence or two; the client trims at a word boundary.
MAX_PRIME_TEXT = 600
MAX_SEED_WORDS = 64
# Keys accepted in one `key` request (a paste is capped at 300 by the page).
MAX_BATCH_KEYS = 400

ROUTES: frozenset[str] = frozenset(
    {
        "health",
        "key",
        "reset",
        "caret",
        "dictionary",
        "dictionary/add",
        "dictionary/delete",
        "dictionary/dismiss",
        "issue/ignore",
    }
)


def normalise_route(path: str) -> str:
    """'/api/demo/dictionary/add?x=1' -> 'dictionary/add' (also accepts '/api/...')."""
    route = path.split("?", 1)[0].strip("/")
    if route in ("api/demo", "api/engine", "api"):
        return ""
    for prefix in ("api/demo/", "api/engine/", "api/"):
        if route.startswith(prefix):
            return route[len(prefix) :]
    return route


@dataclass
class DemoSession:
    """One isolated typing session: its own preferences, engine and state machine."""

    session_id: str
    preference_store: SQLitePreferenceStore
    engine: TypenEngine
    session: InputSessionManager
    db_path: Path
    last_seen: float = field(default_factory=time.monotonic)
    seq: int | None = None
    locale: str | None = None


class SessionPool:
    """
    Per-visitor sessions. The mmap language resources and snippet engine are
    shared read-only; everything stateful - custom dictionary, reverted-word
    suggestions, word buffer, sentence capitaliser and undo ledger - is isolated
    per `session_id`, so two people typing at once never see each other's
    corrections. Idle sessions are evicted (LRU + TTL) and their SQLite file
    deleted.
    """

    def __init__(
        self,
        resource_manager: ResourceManager,
        snippet_engine: SnippetEngine | None,
        entitlement_gate: EntitlementCheckPort | None,
        work_dir: Path,
        max_sessions: int = 64,
        idle_ttl_s: float = 30 * 60,
    ) -> None:
        self._resources = resource_manager
        self._snippets = snippet_engine
        self._gate = entitlement_gate
        self._local_ai = LocalModelManager(is_pro_entitled=True, resource_manager=resource_manager)
        self._local_ai.load_model()
        self._dir = work_dir / "web_sessions"
        self._dir.mkdir(parents=True, exist_ok=True)
        self._max = max_sessions
        self._ttl = idle_ttl_s
        self._sessions: dict[str, DemoSession] = {}
        self._lock = threading.Lock()

    @staticmethod
    def is_valid_id(session_id: str) -> bool:
        return bool(SESSION_ID_RE.fullmatch(session_id))

    def get(self, session_id: str) -> DemoSession:
        return self.get_or_create(session_id)[0]

    def get_or_create(self, session_id: str) -> tuple[DemoSession, bool]:
        """Return the visitor's session and whether it was created just now."""
        with self._lock:
            existing = self._sessions.get(session_id)
            if existing is not None:
                existing.last_seen = time.monotonic()
                return existing, False
            self._evict_locked()
            db_path = self._dir / f"{session_id}.sqlite3"
            store = SQLitePreferenceStore(db_path)
            adaptive_lm = AdaptivePersonalLM()
            store.overlay.set_personal_lm_scorer(adaptive_lm.score_boost)
            engine = TypenEngine(
                resource_manager=self._resources,
                preferences=store.overlay,
                local_ai=self._local_ai,
            )
            session = InputSessionManager(
                engine=engine,
                injector=None,
                snippet_matcher=self._snippets,
                entitlement_gate=self._gate,
                active_region=store.overlay.active_region,
                adaptive_lm=adaptive_lm,
            )
            values = store.get_all_typed("correction")
            values.update(store.get_all_typed("dictionary"))
            values.update(store.get_all_typed("language"))
            session.configure_features(CorrectionFeatures.from_mapping(values))
            created = DemoSession(
                session_id=session_id,
                preference_store=store,
                engine=engine,
                session=session,
                db_path=db_path,
            )
            self._sessions[session_id] = created
            return created, True

    def use(self, visitor: DemoSession) -> None:
        """Point the shared context checker's second opinion at this visitor's engine."""
        self._local_ai.set_context_judge(visitor.engine.swap_margin)

    def _evict_locked(self) -> None:
        now = time.monotonic()
        for sid in [sid for sid, s in self._sessions.items() if now - s.last_seen > self._ttl]:
            self._drop_locked(sid)
        while len(self._sessions) >= self._max:
            oldest = min(self._sessions.values(), key=lambda s: s.last_seen)
            self._drop_locked(oldest.session_id)

    def _drop_locked(self, session_id: str) -> None:
        dropped = self._sessions.pop(session_id, None)
        if dropped is None:
            return
        for suffix in ("", "-wal", "-shm"):
            try:
                Path(str(dropped.db_path) + suffix).unlink(missing_ok=True)
            except OSError:
                pass

    def close(self) -> None:
        with self._lock:
            for sid in list(self._sessions):
                self._drop_locked(sid)

    def __len__(self) -> int:
        return len(self._sessions)


class EngineHost:
    """
    One engine per process, many isolated visitor sessions, and a JSON request
    handler shared by every transport.
    """

    def __init__(
        self,
        *,
        work_dir: Path,
        resource_manager: ResourceManager | None = None,
        snippet_engine: SnippetEngine | None = None,
        entitlement_gate: EntitlementCheckPort | None = None,
        bundled_dir: Path = DEFAULT_BUNDLED_DIR,
        domain_packs: frozenset[str] = DEMO_DOMAIN_PACKS,
        snippets: tuple[tuple[str, str], ...] = DEMO_SNIPPETS,
        max_sessions: int = 64,
        idle_ttl_s: float = 30 * 60,
    ) -> None:
        work_dir.mkdir(parents=True, exist_ok=True)
        self.work_dir = work_dir
        if resource_manager is None:
            resource_manager = ResourceManager(
                bundled_dir=bundled_dir, user_resources_dir=work_dir / "resources"
            )
            resource_manager.load_best_available()
            resource_manager.set_enabled_domain_packs(set(domain_packs))
        self.resource_manager = resource_manager
        if snippet_engine is None:
            snippet_engine = SnippetEngine(
                case_matching=bool(settings_schema.default_for("snippet_case_matching")),
                prefix=str(settings_schema.default_for("snippet_prefix")),
            )
            for trigger, expansion in snippets:
                snippet_engine.add_snippet(trigger, expansion)
        self.snippet_engine = snippet_engine
        self.pool = SessionPool(
            resource_manager,
            snippet_engine,
            entitlement_gate,
            work_dir,
            max_sessions=max_sessions,
            idle_ttl_s=idle_ttl_s,
        )
        # The key-event state machines are not thread-safe.
        self.lock = threading.Lock()

    # --- info ----------------------------------------------------------------

    @property
    def lexicon_version(self) -> str:
        return str(self.resource_manager.active_bundle.version)

    @property
    def word_count(self) -> int:
        return int(self.resource_manager.active_bundle.lexicon.word_count)

    def health(self) -> dict[str, Any]:
        return {
            "ok": True,
            "engine": "typen",
            "version": __version__,
            "lexicon_version": self.lexicon_version,
            "word_count": self.word_count,
            "sessions": len(self.pool),
        }

    def telemetry(
        self,
        session: InputSessionManager,
        *,
        action: str = "PASS_THROUGH",
        plan: dict[str, Any] | None = None,
        reason: str | None = None,
        reverted: str | None = None,
        latency_ms: float = 0.0,
        session_new: bool = False,
    ) -> dict[str, Any]:
        tx = session.transaction_ledger.active_transaction
        undo = f'"{tx.corrected_token}" -> "{tx.original_token}"' if tx is not None else None
        pred = session.active_prediction if session.has_active_prediction else None
        pred_dict = (
            {"mode": pred.mode, "display_text": pred.display_text, "full_word": pred.full_word}
            if pred is not None
            else None
        )
        return {
            "action": action,
            "plan": plan,
            "reason": reason,
            "reverted_word": reverted,
            "latency_ms": latency_ms,
            "current_word": session.word_buffer.current_word,
            "buffer_state": session.word_buffer.state.value,
            "sentence_state": session.capitaliser.state.value,
            "active_undo": undo,
            "prediction": pred_dict,
            # Words Typen is unsure about: the page underlines them and offers the suggestion on
            # right-click, as the desktop app does.
            "issues": [
                {"id": i.issue_id, "word": i.word, "suggestion": i.suggestion, "kind": i.kind, "before": i.before_word}
                for i in session.issues.items()
            ],
            "word_count": self.word_count,
            "session_new": session_new,
        }

    # --- request handling ----------------------------------------------------

    def handle(
        self,
        method: str,
        route: str,
        payload: dict[str, Any] | None,
        session_id: str,
    ) -> tuple[int, dict[str, Any]]:
        """
        Serve one demo request. `route` is already normalised (see
        `normalise_route`). Returns (HTTP status, JSON body).
        """
        payload = payload if isinstance(payload, dict) else {}
        method = method.upper()
        if route not in ROUTES:
            return 404, {"ok": False, "error": "unknown route"}
        if route == "health":
            return 200, self.health()

        if not session_id:
            session_id = str(payload.get("session_id", ""))
        if not self.pool.is_valid_id(session_id):
            return 400, {"ok": False, "error": "missing or invalid session id"}

        with self.lock:
            visitor, created = self.pool.get_or_create(session_id)
            store = visitor.preference_store
            sess = visitor.session

            if created:
                for word in _clean_words(payload.get("words")):
                    store.add_custom_word(word)
            self.pool.use(visitor)
            locale = payload.get("locale")
            if isinstance(locale, str) and locale[:35] != visitor.locale:
                visitor.locale = locale[:35]
                region = region_for_locale_tag(visitor.locale)
                store.set_resolved_region(region)
                sess.set_active_region(region)

            if route == "dictionary":
                return 200, _dictionary(store)

            if method != "POST":
                return 405, {"ok": False, "error": "POST required"}

            if route.startswith("dictionary/"):
                word = str(payload.get("word", "")).strip()
                if word and len(word) <= 64 and " " not in word:
                    if route.endswith("/add"):
                        store.add_custom_word(word)
                    elif route.endswith("/delete"):
                        store.remove_custom_word(word)
                    else:
                        store.dismiss_suggested_word(word)
                return 200, _dictionary(store)

            if route == "issue/ignore":
                raw_id = payload.get("id")
                if isinstance(raw_id, int) and not isinstance(raw_id, bool):
                    sess.issues.dismiss(raw_id)
                return 200, self.telemetry(sess, session_new=created)

            raw_seq = payload.get("seq")
            seq = raw_seq if isinstance(raw_seq, int) and not isinstance(raw_seq, bool) else None
            stale = seq is not None and not created and (visitor.seq is None or seq != visitor.seq + 1)
            if seq is not None:
                visitor.seq = seq

            if route == "reset":
                sess.reset_all_state()
                sess.issues.clear()
                return 200, self.telemetry(sess, session_new=created)

            if route == "caret":
                raw_text = payload.get("text")
                if raw_text is not None:
                    sess.resync_from_caret(_clean_text(raw_text))
                else:
                    sess.on_mouse_click_or_caret_move()
                return 200, self.telemetry(sess, session_new=created)

            # route == "key": one key ({key_name, char}) or a batch ({keys: [...]}).
            # The page sends every key it queued while the previous request was
            # in flight as one batch, so a fast typist or a paste costs one
            # round trip instead of one per character.
            keys = _clean_keys(payload)
            if not keys:
                return 400, {"ok": False, "error": "no key"}
            text = _clean_text(payload.get("text"))
            rebuilt = created or stale
            if stale:
                for word in _clean_words(payload.get("words")):
                    store.add_custom_word(word)
            if payload.get("resync") is True:
                sess.resync_from_caret(text)
                sess.refresh_prediction()
            elif rebuilt:
                sess.prime_from_text(text, typed_at_ms=_previous_key_time(payload, keys[-1]))
                sess.refresh_prediction()
            compact = payload.get("compact") is True
            results = [self._handle_key(sess, k, rebuilt and i == 0, compact=compact) for i, k in enumerate(keys)]
            body = dict(results[-1])
            if compact:
                state = self.telemetry(sess)
                body["prediction"] = state["prediction"]
                body["issues"] = state["issues"]
            body["results"] = results
            body["session_new"] = rebuilt
            return 200, body

    def _handle_key(
        self, sess: InputSessionManager, key: _Key, session_new: bool, *, compact: bool = False
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        if key.accept is not None and not sess.offer_prediction(*key.accept):
            sess.drop_prediction()
        outcome = sess.handle_key_event(
            KeyEvent(key_name=key.key_name, char=key.char, timestamp_ms=key.timestamp_ms),
            suppress_delimiter_on_replace=True,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        plan: dict[str, Any] | None = None
        if outcome.replacement_plan is not None:
            p = outcome.replacement_plan
            plan = {
                "backspaces_to_send": p.backspaces_to_send,
                "text_to_inject": p.text_to_inject,
                "original_full": p.original_full,
                "target_full": p.target_full,
            }
        reason = outcome.decision.reason.value if outcome.decision else outcome.reason_tag
        if compact:
            return {
                "action": outcome.action.value,
                "plan": plan,
                "reason": reason,
                "reverted_word": outcome.reverted_word,
                "latency_ms": round(elapsed_ms, 2),
            }
        return self.telemetry(
            sess,
            action=outcome.action.value,
            plan=plan,
            reason=reason,
            reverted=outcome.reverted_word,
            latency_ms=elapsed_ms,
            session_new=session_new,
        )

    def close(self) -> None:
        self.pool.close()


@dataclass(frozen=True, slots=True)
class _Key:
    key_name: str
    char: str
    timestamp_ms: float
    page_t: float | None = None  # the page's own clock reading, if it sent one
    accept: tuple[str, str, str] | None = None  # the suggestion the visitor accepted


def _page_time(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _clean_keys(payload: dict[str, Any]) -> list[_Key]:
    """
    Normalise a single key or a `keys` batch. Each item may carry `t`, the
    page's monotonic clock in ms; the server rebuilds the real spacing between
    keys from it (the double-Backspace gesture has a time limit), anchored so
    the last key is "now".
    """
    raw = payload.get("keys")
    items = raw if isinstance(raw, list) else [payload]
    items = [i for i in items if isinstance(i, dict) and str(i.get("key_name", ""))][:MAX_BATCH_KEYS]
    if not items:
        return []
    now_ms = time.time() * 1000.0
    stamps = [_page_time(i.get("t")) for i in items]
    last = next((s for s in reversed(stamps) if s is not None), None)
    out: list[_Key] = []
    for item, t in zip(items, stamps, strict=True):
        ts = now_ms if t is None or last is None else now_ms - max(0.0, last - t)
        out.append(
            _Key(
                key_name=str(item.get("key_name", ""))[:32],
                char=str(item.get("char", ""))[:1],
                timestamp_ms=ts,
                page_t=t,
                accept=_clean_accept(item.get("accept")),
            )
        )
    return out


def _clean_accept(value: object) -> tuple[str, str, str] | None:
    if not isinstance(value, dict):
        return None
    parts = [value.get(k) for k in ("mode", "display_text", "full_word")]
    if not all(isinstance(p, str) and 0 < len(p) <= 80 for p in parts):
        return None
    mode, display, full = (str(p) for p in parts)
    if any(ch in display + full for ch in "\n\r\t"):
        return None
    return mode, display, full


def _previous_key_time(payload: dict[str, Any], last_key: _Key) -> float | None:
    """
    Server-clock time of the last key the page sent in an *earlier* batch
    (`prev_t`, on the page's clock), mapped the same way `_clean_keys` mapped
    this batch. Lets a freshly primed session time the double-space gesture.
    """
    prev_t = _page_time(payload.get("prev_t"))
    if prev_t is None or last_key.page_t is None:
        return None
    return last_key.timestamp_ms - max(0.0, last_key.page_t - prev_t)


def _dictionary(store: SQLitePreferenceStore) -> dict[str, Any]:
    return {"words": store.list_custom_words(), "suggested": store.list_suggested_words()}


def _clean_text(value: object) -> str:
    text = value if isinstance(value, str) else ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if len(text) > MAX_PRIME_TEXT:
        # Keep the tail, starting at a word boundary.
        tail = text[-MAX_PRIME_TEXT:]
        cut = tail.find(" ")
        text = tail[cut + 1 :] if cut >= 0 else tail
    return text


def _clean_words(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value[:MAX_SEED_WORDS]:
        if isinstance(item, str):
            w = item.strip()
            if w and len(w) <= 64 and " " not in w:
                out.append(w)
    return out
