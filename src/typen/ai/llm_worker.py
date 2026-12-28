"""
Optional llama.cpp worker for whole-sentence proofreading with a small GGUF model.

The model lives on a dedicated background thread so a slow generation can never block the
typing hot path. It runs either in llama.cpp's own `llama-server`, downloaded next to the model
(bound to 127.0.0.1 with a per-session key), or through the optional `llama-cpp-python`
package. Without either, `start()` raises `LlmUnavailable` and the manager reports the LLM as
unavailable instead of "loaded".
"""

from __future__ import annotations

import json
import logging
import os
import queue
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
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


def find_llama_server(folder: Path) -> Path | None:
    """The `llama-server` executable unpacked somewhere under `folder`, if any."""
    name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    if not folder.is_dir():
        return None
    return next((p for p in sorted(folder.rglob(name)) if p.is_file()), None)


def _die_with_parent() -> None:
    """Linux child setup: the server gets SIGTERM if Typen exits without closing it."""
    import ctypes
    import signal

    ctypes.CDLL(None).prctl(1, int(signal.SIGTERM))  # PR_SET_PDEATHSIG


def _kill_with_parent(proc: subprocess.Popen[bytes]) -> Any:
    """Windows: a job object that ends the server when Typen's handle to it closes (also on a crash)."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class _Limits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD), ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _Limits), ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _ExtendedLimits()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    kernel32.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info))
    kernel32.AssignProcessToJobObject(wintypes.HANDLE(job), wintypes.HANDLE(int(proc._handle)))  # type: ignore[attr-defined]
    return job


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class LlamaServer:
    """A private `llama-server` child process with the `create_chat_completion` shape of llama_cpp.Llama."""

    def __init__(self, server: Path, model_path: Path, *, n_ctx: int, n_threads: int, timeout: float = 120.0) -> None:
        self._key = secrets.token_urlsafe(24)
        self._base = f"http://127.0.0.1:{_free_port()}"
        args = [
            str(server), "-m", str(model_path), "-c", str(n_ctx), "-t", str(n_threads), "-np", "1",
            "--host", "127.0.0.1", "--port", self._base.rsplit(":", 1)[1], "--api-key", self._key,
            "--no-webui", "--offline", "--log-disable",
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(  # noqa: S603 (our own pinned, checksum-verified binary)
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            cwd=str(server.parent), creationflags=flags,
            preexec_fn=_die_with_parent if sys.platform.startswith("linux") else None,  # noqa: PLW1509
        )
        try:
            self._job = _kill_with_parent(self._proc)
        except Exception:
            log.debug("could not tie llama-server to Typen's lifetime", exc_info=True)
            self._job = None
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise LlmUnavailable(f"llama-server exited with code {self._proc.returncode}")
            try:
                with urllib.request.urlopen(f"{self._base}/health", timeout=2) as response:  # noqa: S310
                    if response.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.25)
        self.close()
        raise LlmUnavailable("llama-server did not start in time")

    def create_chat_completion(self, *, messages: list[dict[str, str]], temperature: float, max_tokens: int) -> Any:
        body = json.dumps({"messages": messages, "temperature": temperature, "max_tokens": max_tokens}).encode()
        request = urllib.request.Request(  # noqa: S310 (loopback only)
            f"{self._base}/v1/chat/completions",
            body,
            {"Content-Type": "application/json", "Authorization": f"Bearer {self._key}"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
            return json.load(response)

    def close(self) -> None:
        if self._proc.poll() is None:
            self._proc.kill()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                log.debug("llama-server did not exit after kill")


class LlamaCppWorker:
    """Owns one `llama_cpp.Llama` instance and serves rewrite requests from a queue."""

    def __init__(
        self,
        model_path: Path,
        *,
        n_ctx: int = 1024,
        n_threads: int = 0,
        factory: Callable[..., Any] | None = None,
        server: Path | None = None,
    ) -> None:
        self._path = model_path
        self._n_ctx = n_ctx
        self._n_threads = n_threads or max(1, min(8, (os.cpu_count() or 2) // 2))
        self._factory = factory
        self._server = server
        self._pending = 0
        self._pending_lock = threading.Lock()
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

    @property
    def busy(self) -> bool:
        """A request is queued or running (a pause check skips the model instead of waiting)."""
        with self._pending_lock:
            return self._pending > 0

    def start(self, timeout: float = 120.0) -> None:
        """Load the model on the worker thread and wait until it is usable (or failed)."""
        if self._factory is None and self._server is None and not llama_cpp_available():
            raise LlmUnavailable("llama.cpp runtime is not installed (download the model again to add it)")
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

    def rewrite(self, text: str, timeout: float = 20.0, *, whole_answer_check: bool = True) -> str | None:
        """
        Proofread `text`. With `whole_answer_check`, None when the answer as a whole is not a
        safe, small edit; without it the answer is returned for the caller to vet edit by edit.
        """
        if not self.is_ready or not text.strip() or len(text) > MAX_CHARS:
            return None
        future: Future[str] = Future()
        with self._pending_lock:
            self._pending += 1
        future.add_done_callback(self._finished)
        self._requests.put((text, future))
        try:
            raw = future.result(timeout=timeout)
        except Exception:
            return None
        self._last_used = time.monotonic()
        corrected = raw.strip().strip('"')
        if not whole_answer_check:
            return corrected or None
        return corrected if is_safe_correction(text, corrected) else None

    def _finished(self, _future: Future[str]) -> None:
        with self._pending_lock:
            self._pending = max(0, self._pending - 1)

    # ------------------------------------------------------------------ worker

    def _run(self) -> None:
        try:
            if self._factory is not None:
                llm = self._factory(str(self._path))
            elif self._server is not None:
                llm = LlamaServer(self._server, self._path, n_ctx=self._n_ctx, n_threads=self._n_threads)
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
            if future.cancelled() or future.done():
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
                if not future.done():
                    future.set_exception(exc)
        close = getattr(llm, "close", None)
        if callable(close):
            close()
        del llm
