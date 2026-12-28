"""The accuracy boost: an LLM that also proofreads on the pause check, with llama.cpp downloaded beside it."""

from __future__ import annotations

import hashlib
import io
import tarfile
import threading
import time
import zipfile
from pathlib import Path

import pytest

from typen.ai.gec_vetting import WordEdit, merge_edits, screened_edits, spelling_variants
from typen.ai.llm_worker import LlamaCppWorker, find_llama_server
from typen.ai.local_model_manager import LocalModelManager
from typen.ai.model_catalog import (
    CATALOG,
    KIND_GEC_ONNX,
    KIND_LLM_GGUF,
    ModelFile,
    ModelSpec,
    llama_runtime_file,
)
from typen.ai.model_store import RUNTIME_DIR, ModelStore, extract_archive

GGUF = b"gguf-test-bytes" * 40


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


RUNTIME_ZIP = _zip({"llama-server.exe": b"MZ", "llama-server": b"#!", "ggml-base.dll": b"dll"})


class _Response(io.BytesIO):
    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _opener(payloads: dict[str, bytes]):
    def open_url(request: object, timeout: float = 0) -> _Response:
        return _Response(payloads[request.full_url])  # type: ignore[attr-defined]

    return open_url


def _file(name: str, data: bytes, *, extract: bool = False) -> ModelFile:
    return ModelFile(name, f"https://example.test/{name}", hashlib.sha256(data).hexdigest(), len(data), extract=extract)


@pytest.fixture
def boost(monkeypatch: pytest.MonkeyPatch) -> ModelSpec:
    spec = ModelSpec(
        model_id="test-boost",
        kind=KIND_LLM_GGUF,
        title="Test boost",
        description="test",
        license="MIT",
        files=(_file("model.gguf", GGUF), _file("runtime.zip", RUNTIME_ZIP, extract=True)),
    )
    monkeypatch.setitem(CATALOG, spec.model_id, spec)
    return spec


def _payloads() -> dict[str, bytes]:
    return {"https://example.test/model.gguf": GGUF, "https://example.test/runtime.zip": RUNTIME_ZIP}


# ------------------------------------------------------------------ runtime download


@pytest.mark.parametrize(
    ("system", "machine", "name"),
    [
        ("win32", "AMD64", "llama-b13745-bin-win-cpu-x64.zip"),
        ("win32", "ARM64", "llama-b13745-bin-win-cpu-arm64.zip"),
        ("linux", "x86_64", "llama-b13745-bin-ubuntu-x64.tar.gz"),
        ("linux", "aarch64", "llama-b13745-bin-ubuntu-arm64.tar.gz"),
        ("darwin", "arm64", "llama-b13745-bin-macos-arm64.tar.gz"),
    ],
)
def test_each_platform_gets_its_own_pinned_llama_cpp_build(system: str, machine: str, name: str) -> None:
    runtime = llama_runtime_file(system, machine)
    assert runtime is not None and runtime.name == name and runtime.extract
    assert runtime.url.startswith("https://github.com/ggml-org/llama.cpp/releases/download/")
    assert len(runtime.sha256) == 64 and runtime.size > 10_000_000


def test_no_runtime_where_llama_cpp_publishes_none() -> None:
    assert llama_runtime_file("darwin", "x86_64") is None


def test_the_boost_download_includes_the_runtime_for_this_machine() -> None:
    spec = CATALOG["llm-qwen2.5-1.5b-q4"]
    runtime = llama_runtime_file()
    assert (runtime in spec.files) is (runtime is not None)
    assert "llm-qwen2.5-0.5b-q4" not in CATALOG


def test_archives_unpack_inside_their_folder(tmp_path: Path) -> None:
    archive = tmp_path / "rt.zip"
    archive.write_bytes(RUNTIME_ZIP)
    extract_archive(archive, tmp_path / "out")
    assert (tmp_path / "out" / "llama-server.exe").read_bytes() == b"MZ"

    tgz = tmp_path / "rt.tar.gz"
    with tarfile.open(tgz, "w:gz") as tf:
        info = tarfile.TarInfo("build/bin/llama-server")
        info.size = 2
        tf.addfile(info, io.BytesIO(b"#!"))
    extract_archive(tgz, tmp_path / "tar-out")
    assert (tmp_path / "tar-out" / "build" / "bin" / "llama-server").read_bytes() == b"#!"


def test_an_archive_reaching_outside_its_folder_is_refused(tmp_path: Path) -> None:
    archive = tmp_path / "evil.zip"
    archive.write_bytes(_zip({"../escaped.txt": b"x"}))
    with pytest.raises(ValueError, match="unsafe path"):
        extract_archive(archive, tmp_path / "out")
    assert not (tmp_path / "escaped.txt").exists()


def test_the_runtime_is_unpacked_on_install_and_required(tmp_path: Path, boost: ModelSpec) -> None:
    store = ModelStore(tmp_path, opener=_opener(_payloads()))
    assert store.install(boost.model_id, background=False).state == "installed"
    runtime = tmp_path / boost.model_id / RUNTIME_DIR
    assert find_llama_server(runtime) is not None

    (runtime / "llama-server.exe").unlink()
    (runtime / "llama-server").unlink()
    import shutil

    shutil.rmtree(runtime)
    assert not store.is_installed(boost.model_id)

    def offline(*_a: object, **_k: object) -> None:
        raise AssertionError("verified files are not downloaded again")

    again = ModelStore(tmp_path, opener=offline)
    assert again.install(boost.model_id, background=False).state == "installed"
    assert find_llama_server(runtime) is not None


# ------------------------------------------------------------------ which edits count


def test_a_deliberate_double_word_is_not_removed() -> None:
    assert screened_edits("She said that that was the best option.", "She said that was the best option.") == []
    assert screened_edits("He had had enough.", "He had enough.") == []
    assert screened_edits("I went to to the shop.", "I went to the shop.") == [WordEdit(3, 4, ())]


def test_expanding_a_contraction_is_not_a_fix() -> None:
    assert screened_edits("Who's coming on Saturday?", "Who is coming on Saturday?") == []
    assert screened_edits("They'd already left.", "They had already left.") == []


def test_the_boost_fixes_what_the_grammar_model_misses() -> None:
    typed = "She is the most smartest and was board."
    edits = screened_edits(typed, "She is the smartest and was bored.")
    assert edits == [WordEdit(3, 4, ()), WordEdit(7, 8, ("bored.",))]


def test_the_boost_may_not_reword_or_americanise() -> None:
    assert screened_edits("The number has dropped since March.", "The number has decreased since March.") == []
    assert screened_edits("Ada is travelling today.", "Ada is traveling today.") == []
    assert screened_edits("We learnt a lot.", "We learned a lot.") == []
    assert screened_edits("That's the reason why I'm asking.", "That's the reason I'm asking.") == []
    assert screened_edits("The crowd were singing loudly.", "The crowd was singing loudly.") == []
    assert screened_edits("He is knowing the answer.", "He knows the answer.") == []


def test_sound_alikes_and_word_forms_are_fixes() -> None:
    assert spelling_variants("neighbours", "neighbors") and spelling_variants("spelt", "spelled")
    assert not spelling_variants("board", "bored")
    assert screened_edits("Let me no if you need anything.", "Let me know if you need anything.") != []
    assert screened_edits("He through the ball.", "He threw the ball.") != []
    assert screened_edits("This is the worse day.", "This is the worst day.") != []
    assert screened_edits("The manager have approved it.", "The manager has approved it.") != []


def test_i_keeps_its_capital_to_itself() -> None:
    assert screened_edits("They invited my wife and I.", "They invited my wife and me.") == [
        WordEdit(5, 6, ("me.",))
    ]
    assert screened_edits("Me and him went home.", "He and I went home.") == [
        WordEdit(0, 1, ("He",)),
        WordEdit(2, 3, ("I",)),
    ]


def test_a_contraction_may_take_a_different_verb_but_is_never_just_expanded() -> None:
    edits = screened_edits("There's many reasons to stay.", "There are many reasons to stay.")
    assert edits == [WordEdit(0, 1, ("There", "are"))]
    from typen.ai.gec_vetting import apply_edits

    assert apply_edits("There's many reasons to stay.", edits) == "There are many reasons to stay."
    assert screened_edits("There's a reason.", "There is a reason.") == []
    assert screened_edits("She's left already.", "She has left already.") == []
    assert screened_edits("I'm supposed to go.", "I was supposed to go.") == []
    assert screened_edits("We're going.", "We were going.") == []


def test_a_swap_the_grammar_model_is_strongly_against_is_dropped() -> None:
    typed = "The office opens next year."

    def score(source: str, targets: list[str]) -> list[float]:
        return [0.0, *(-5.0 for _ in targets[1:])]

    assert screened_edits(typed, "The office open next year.") != []
    assert screened_edits(typed, "The office open next year.", score) == []


def test_merging_prefers_the_first_list_where_edits_overlap() -> None:
    llm = [WordEdit(1, 2, ("know",))]
    gec = [WordEdit(1, 2, ("new",)), WordEdit(4, 5, ("their",))]
    assert merge_edits(llm, gec) == [WordEdit(1, 2, ("know",)), WordEdit(4, 5, ("their",))]
    assert merge_edits([], gec) == gec


# ------------------------------------------------------------------ the pause check


class _Llama:
    def __init__(self, answer: str, gate: threading.Event | None = None) -> None:
        self.answer, self.gate, self.calls = answer, gate, 0

    def create_chat_completion(self, **_kwargs: object) -> dict[str, object]:
        self.calls += 1
        if self.gate is not None:
            self.gate.wait(5)
        return {"choices": [{"message": {"content": self.answer}}]}


class _Gec:
    def __init__(self, rewrite: str, scores: dict[str, float]) -> None:
        self.rewrite, self.scores = rewrite, scores

    def correct(self, text: str) -> str:
        return self.rewrite

    def score_targets(self, source: str, targets: list[str]) -> list[float]:
        return [self.scores.get(t, -50.0) for t in targets]


def _manager(tmp_path: Path, boost: ModelSpec, monkeypatch: pytest.MonkeyPatch, llama: _Llama, gec: _Gec) -> LocalModelManager:
    gec_spec = ModelSpec("test-gec", KIND_GEC_ONNX, "g", "g", "MIT", (_file("g.onnx", b"onnx"),))
    monkeypatch.setitem(CATALOG, gec_spec.model_id, gec_spec)
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", gec_spec.model_id)
    payloads = {**_payloads(), "https://example.test/g.onnx": b"onnx"}
    store = ModelStore(tmp_path, opener=_opener(payloads))
    for mid in (gec_spec.model_id, boost.model_id):
        store.install(mid, background=False)
    ai = LocalModelManager(
        is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda f: gec, llm_factory=lambda p: llama
    )
    ai.load_model()
    deadline = time.monotonic() + 5
    while not ai.has_llm and time.monotonic() < deadline:
        time.sleep(0.02)
    assert ai.has_llm, "an installed boost loads by itself"
    return ai


def test_both_models_fix_the_sentence_on_a_pause(
    tmp_path: Path, boost: ModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    typed = "I now she was board in the lecture."
    gec = _Gec(
        "I know she was board in the lecture.",
        {typed: -20.0, "I know she was board in the lecture.": -10.0, "I now she was bored in the lecture.": -21.0},
    )
    llama = _Llama("I now she was bored during the lecture.")
    ai = _manager(tmp_path, boost, monkeypatch, llama, gec)
    try:
        suggestion = ai.evaluate_sentence(typed, pause_elapsed_ms=450.0)
        assert suggestion is not None
        assert suggestion.trusted_sentence == "I know she was board in the lecture."
        llama.answer = "I now she was bored in the lecture."
        suggestion = ai.evaluate_sentence(typed, pause_elapsed_ms=450.0)
        assert suggestion is not None
        assert suggestion.trusted_sentence == "I know she was bored in the lecture."
    finally:
        ai.unload_model()


def test_a_busy_boost_is_skipped_instead_of_waited_for(
    tmp_path: Path, boost: ModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = threading.Event()
    llama = _Llama("I know what you mean.", gate)
    ai = _manager(tmp_path, boost, monkeypatch, llama, _Gec("I now what you mean.", {}))
    try:
        worker = ai._llm
        assert isinstance(worker, LlamaCppWorker)
        slow = threading.Thread(target=worker.rewrite, args=("I now what you mean.",), kwargs={"timeout": 5})
        slow.start()
        deadline = time.monotonic() + 2
        while llama.calls == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert worker.busy
        started = time.monotonic()
        assert ai.evaluate_sentence("I now what you mean.", pause_elapsed_ms=450.0) is None
        assert time.monotonic() - started < 1.0 and llama.calls == 1
        gate.set()
        slow.join(5)
        assert not worker.busy
    finally:
        gate.set()
        ai.unload_model()
