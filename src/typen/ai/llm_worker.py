"""
Optional llama.cpp worker for whole-sentence rewrites with a small GGUF model.

The model lives on a dedicated background thread so a slow generation can never block the
typing hot path. `llama-cpp-python` is an optional dependency; without it `start()` raises
`LlmUnavailable` and the manager reports the LLM as unavailable instead of "loaded".
"""

from __future__ import annotations

import logging
import queue
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Final

from typen.ai.gec_onnx import is_safe_correction

log = logging.getLogger(__name__)

_SYSTEM_PROMPT: Final[str] = (
    "You are a careful proofreader. Fix spelling, grammar and punctuation in the user's text "
    "without changing its meaning, tone, names, numbers or language variant. Reply with the "
    "corrected text only."
)
MAX_CHARS: Final[int] = 800


class LlmUnavailable(RuntimeError):
    pass


def llama_cpp_available() -> bool:
    try:
        import llama_cpp  # noqa: F401
    except Exception:
        return False
    return True


class LlamaCppWorker:
    """Owns one `llama_cpp.Llama` instance and serves rewrite requests from a queue."""

    def __init__(
        self,
        model_path: Path,
        *,
        n_ctx: int = 1024,
        n_threads: int = 4,
        factory: Callable[..., Any] | None = None,
    ) -> None:
        self._path = model_path
        self._n_ctx = n_ctx
        self._n_threads = n_threads
        self._factory = factory
        self._requests: queue.Queue[tuple[str, Future[str]] | None] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._load_error: str = ""
        self._last_used = time.monotonic()

    @property
    def is_ready(self) -> bool:
        return self._ready.is_set() and not self._load_error

    @property
    def last_used(self) -> float:
        return self._last_used

    def start(self, timeout: float = 120.0) -> None:
        """Load the model on the worker thread and wait until it is usable (or failed)."""
        if self._factory is None and not llama_cpp_available():
            raise LlmUnavailable("llama.cpp runtime is not installed (install Typen's 'local-llm' extra)")
        if not self._path.exists():
            raise LlmUnavailable("model file missing")
        self._thread = threading.Thread(target=self._run, name="typen-llm-worker", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout):
            raise LlmUnavailable("model did not finish loading in time")
        if self._load_error:
            raise LlmUnavailable(self._load_error)

    def stop(self) -> None:
        self._requests.put(None)
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._thread = None
        self._ready.clear()

    def rewrite(self, text: str, timeout: float = 20.0) -> str | None:
        """Proofread `text`; returns None when the model's answer is not a safe, small edit."""
        if not self.is_ready or not text.strip() or len(text) > MAX_CHARS:
            return None
        future: Future[str] = Future()
        self._requests.put((text, future))
        try:
            raw = future.result(timeout=timeout)
        except Exception:
            return None
        self._last_used = time.monotonic()
        corrected = raw.strip().strip('"')
        return corrected if is_safe_correction(text, corrected) else None

    # ------------------------------------------------------------------ worker

    def _run(self) -> None:
        try:
            if self._factory is not None:
                llm = self._factory(str(self._path))
            else:
                from llama_cpp import Llama

                llm = Llama(
                    model_path=str(self._path),
                    n_ctx=self._n_ctx,
                    n_threads=self._n_threads,
                    verbose=False,
                )
        except Exception as exc:
            self._load_error = f"could not load the language model: {exc}"
            self._ready.set()
            return
        self._ready.set()
        while True:
            item = self._requests.get()
            if item is None:
                break
            text, future = item
            if future.cancelled():
                continue
            try:
                result = llm.create_chat_completion(
                    messages=[
                        {"role": "system", "content": _SYSTEM_PROMPT},
                        {"role": "user", "content": text},
                    ],
                    temperature=0.0,
                    max_tokens=min(256, len(text) + 64),
                )
                future.set_result(str(result["choices"][0]["message"]["content"]))
            except Exception as exc:
                future.set_exception(exc)
        del llm
