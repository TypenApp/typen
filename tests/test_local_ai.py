"""Honest on-device model state: download verification, loading, idle and explicit unload."""

from __future__ import annotations

import dataclasses
import hashlib
import io
import os
import time
from pathlib import Path

import pytest

from typen.ai import model_catalog
from typen.ai.gec_onnx import OnnxGecModel, is_safe_correction
from typen.ai.llm_worker import LlamaCppWorker
from typen.ai.local_model_manager import LocalModelManager
from typen.ai.model_catalog import CATALOG, KIND_GEC_ONNX, KIND_LLM_GGUF, ModelFile, ModelSpec
from typen.ai.model_store import ModelStore

PAYLOAD = b"typen-test-model-bytes" * 50


def _spec(model_id: str = "test-gec", *, sha: str | None = None, kind: str = KIND_GEC_ONNX) -> ModelSpec:
    digest = sha or hashlib.sha256(PAYLOAD).hexdigest()
    return ModelSpec(
        model_id=model_id,
        kind=kind,
        title="Test model",
        description="test",
        license="MIT",
        files=(ModelFile("model.bin", "https://example.test/model.bin", digest, len(PAYLOAD)),),
    )


class _Response(io.BytesIO):
    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _opener(data: bytes = PAYLOAD):
    def open_url(request: object, timeout: float = 0) -> _Response:
        return _Response(data)

    return open_url


@pytest.fixture
def catalog(monkeypatch: pytest.MonkeyPatch) -> ModelSpec:
    spec = _spec()
    monkeypatch.setitem(CATALOG, spec.model_id, spec)
    return spec


class FakeGec:
    def correct(self, text: str) -> str:
        return text.replace("teh", "the")


class ScoringGec:
    """A grammar model that pads its rewrite and scores every target as given."""

    def __init__(self, rewrite: str, scores: dict[str, float]) -> None:
        self.rewrite, self.scores = rewrite, scores

    def correct(self, text: str) -> str:
        return self.rewrite

    def score_targets(self, source: str, targets: list[str]) -> list[float]:
        return [self.scores.get(t, -50.0) for t in targets]


def _install(tmp_path: Path, spec: ModelSpec) -> ModelStore:
    store = ModelStore(tmp_path, opener=_opener())
    store.install(spec.model_id, background=False)
    assert store.is_installed(spec.model_id)
    return store


# ------------------------------------------------------------------ store


def test_download_is_verified_and_marked_installed(tmp_path: Path, catalog: ModelSpec) -> None:
    store = ModelStore(tmp_path, opener=_opener())
    assert store.state(catalog.model_id).state == "not_installed"
    state = store.install(catalog.model_id, background=False)
    assert state.state == "installed"
    assert (tmp_path / catalog.model_id / "model.bin").read_bytes() == PAYLOAD


def test_corrupt_download_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = _spec("test-bad", sha="0" * 64)
    monkeypatch.setitem(CATALOG, spec.model_id, spec)
    store = ModelStore(tmp_path, opener=_opener())
    state = store.install(spec.model_id, background=False)
    assert state.state == "failed"
    assert "integrity" in state.error
    assert not store.is_installed(spec.model_id)
    assert not (tmp_path / spec.model_id).exists()


def test_http_urls_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = _spec("test-http")
    file = dataclasses.replace(spec.files[0], url="http://example.test/model.bin")
    monkeypatch.setitem(CATALOG, spec.model_id, dataclasses.replace(spec, files=(file,)))
    store = ModelStore(tmp_path, opener=_opener())
    assert store.install(spec.model_id, background=False).state == "failed"


def test_cancelled_download_leaves_nothing_installed(tmp_path: Path, catalog: ModelSpec) -> None:
    store = ModelStore(tmp_path, opener=_opener())

    def cancel_immediately(done: int, total: int) -> None:
        store.cancel(catalog.model_id)

    store.install(catalog.model_id, on_progress=cancel_immediately, background=False)
    assert not store.is_installed(catalog.model_id)


def _bundle(tmp_path: Path, spec: ModelSpec) -> Path:
    shipped = tmp_path / "shipped"
    ModelStore(shipped, opener=_opener()).install(spec.model_id, background=False)
    return shipped


def test_a_model_shipped_with_the_app_counts_as_installed_and_cannot_be_removed(
    tmp_path: Path, catalog: ModelSpec
) -> None:
    shipped = _bundle(tmp_path, catalog)
    store = ModelStore(tmp_path / "user", opener=_opener(b"never fetched"), bundled_dir=shipped)
    assert store.is_bundled(catalog.model_id) and store.is_installed(catalog.model_id)
    assert store.model_dir(catalog.model_id) == shipped / catalog.model_id
    assert store.install(catalog.model_id, background=False).state == "installed"
    assert not (tmp_path / "user" / catalog.model_id).exists()
    store.remove(catalog.model_id)
    assert (shipped / catalog.model_id / "model.bin").read_bytes() == PAYLOAD
    assert store.state(catalog.model_id).state == "installed"


def test_an_incomplete_shipped_copy_is_ignored(tmp_path: Path, catalog: ModelSpec) -> None:
    shipped = _bundle(tmp_path, catalog)
    (shipped / catalog.model_id / "model.bin").write_bytes(b"short")
    store = ModelStore(tmp_path / "user", opener=_opener(), bundled_dir=shipped)
    assert not store.is_bundled(catalog.model_id) and not store.is_installed(catalog.model_id)
    assert store.install(catalog.model_id, background=False).state == "installed"
    assert store.model_dir(catalog.model_id) == tmp_path / "user" / catalog.model_id


def test_a_download_of_a_shipped_model_is_dropped(tmp_path: Path, catalog: ModelSpec) -> None:
    _install(tmp_path / "user", catalog)
    store = ModelStore(tmp_path / "user", opener=_opener(), bundled_dir=_bundle(tmp_path, catalog))
    assert store.drop_unneeded_downloads() == [catalog.model_id]
    assert not (tmp_path / "user" / catalog.model_id).exists()
    assert store.is_installed(catalog.model_id) and store.drop_unneeded_downloads() == []


def test_a_download_of_a_retired_model_is_dropped(tmp_path: Path) -> None:
    retired = tmp_path / model_catalog.RETIRED_MODEL_IDS[0]
    retired.mkdir()
    (retired / "model.gguf").write_bytes(b"old")
    (tmp_path / "unrelated").mkdir()
    assert ModelStore(tmp_path).drop_unneeded_downloads() == [model_catalog.RETIRED_MODEL_IDS[0]]
    assert not retired.exists() and (tmp_path / "unrelated").exists()
    assert not set(model_catalog.RETIRED_MODEL_IDS) & set(CATALOG)


def test_a_shipped_grammar_model_loads_and_reports_as_built_in(
    tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    shipped = _bundle(tmp_path, catalog)
    folders: list[Path] = []
    ai = LocalModelManager(
        is_pro_entitled=True,
        models_dir=tmp_path / "user",
        bundled_models_dir=shipped,
        gec_factory=lambda folder: folders.append(folder) or FakeGec(),
    )
    assert ai.load_model() == catalog.model_id
    assert folders == [shipped / catalog.model_id]
    entry = next(m for m in ai.status()["models"] if m["id"] == catalog.model_id)
    assert entry["state"] == "loaded" and entry["bundled"] is True


def test_the_grammar_model_is_the_one_that_ships() -> None:
    assert model_catalog.BUNDLED_MODEL_IDS == (model_catalog.DEFAULT_GEC_MODEL_ID,)
    assert all(CATALOG[mid].kind == KIND_GEC_ONNX for mid in model_catalog.BUNDLED_MODEL_IDS)


def test_remove_deletes_files(tmp_path: Path, catalog: ModelSpec) -> None:
    store = _install(tmp_path, catalog)
    assert store.remove(catalog.model_id)
    assert not store.is_installed(catalog.model_id)


def test_catalogue_is_pinned() -> None:
    assert CATALOG
    for spec in CATALOG.values():
        for f in spec.files:
            assert f.url.startswith("https://")
            assert len(f.sha256) == 64
            assert f.size > 0
    assert model_catalog.DEFAULT_GEC_MODEL_ID in CATALOG
    assert model_catalog.recommended_llm_id(2048) is None or model_catalog.recommended_llm_id(2048) in CATALOG


# ------------------------------------------------------------------ manager honesty


def test_context_engine_alone_is_not_a_loaded_model(tmp_path: Path) -> None:
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path)
    assert not ai.is_model_loaded
    assert ai.load_model() == "context-engine"
    assert ai.is_engine_ready
    assert not ai.is_model_loaded
    assert ai.active_model_id is None
    status = ai.status()
    assert status["context_engine"]["state"] == "loaded"
    assert status["any_model_loaded"] is False
    assert all(m["state"] != "loaded" for m in status["models"])


def test_requesting_a_model_that_is_not_downloaded_is_not_reported_loaded(tmp_path: Path) -> None:
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path)
    assert ai.load_model(model_catalog.DEFAULT_GEC_MODEL_ID) == "context-engine"
    assert not ai.is_model_loaded
    entry = next(m for m in ai.status()["models"] if m["id"] == model_catalog.DEFAULT_GEC_MODEL_ID)
    assert entry["state"] == "not_installed"


def test_downloaded_model_loads_and_is_reported(tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(model_catalog, "DEFAULT_GEC_MODEL_ID", catalog.model_id)
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda folder: FakeGec())
    assert ai.load_model() == catalog.model_id
    assert ai.is_model_loaded and ai.has_onnx_session
    entry = next(m for m in ai.status()["models"] if m["id"] == catalog.model_id)
    assert entry["state"] == "loaded"
    suggestion = ai.evaluate_sentence("I saw teh dog yesterday.", triggered_by_hotkey=True)
    assert suggestion is not None
    assert suggestion.suggested_sentence == "I saw the dog yesterday."


def test_failed_model_load_is_surfaced(tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)

    def boom(folder: Path) -> object:
        raise RuntimeError("bad weights")

    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=boom)
    assert ai.load_model() == "context-engine"
    assert not ai.is_model_loaded
    entry = next(m for m in ai.status()["models"] if m["id"] == catalog.model_id)
    assert entry["state"] == "failed"
    assert "bad weights" in entry["error"]


def test_idle_unload_frees_models_but_they_reload_on_demand(
    tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda f: FakeGec())
    ai.load_model()
    assert ai.is_model_loaded
    assert ai.check_idle_unload(now_monotonic=time.monotonic() + 10_000)
    assert not ai.is_model_loaded
    assert ai.is_engine_ready  # the cheap engine stays up
    suggestion = ai.evaluate_sentence("teh cat sat.", triggered_by_hotkey=True)
    assert suggestion is not None and suggestion.suggested_sentence.startswith("the cat")
    assert ai.is_model_loaded  # reloaded on demand


def test_explicit_unload_is_respected(tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda f: FakeGec())
    ai.load_model()
    ai.unload_model()
    assert not ai.is_model_loaded and not ai.is_engine_ready
    assert ai.evaluate_sentence("teh cat sat.", triggered_by_hotkey=True) is None
    assert not ai.is_model_loaded  # nothing silently reloads
    ai.load_model()
    assert ai.is_model_loaded and ai.is_engine_ready


def test_remove_model_unloads_it(tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda f: FakeGec())
    ai.load_model()
    ai.remove_model(catalog.model_id)
    assert not ai.is_model_loaded
    assert not store.is_installed(catalog.model_id)


def test_vetted_model_edits_are_trusted_and_the_padding_is_dropped(
    tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)
    typed = "I now what you mean."
    gec = ScoringGec("I know what you really mean.", {typed: -20.0, "I know what you mean.": -10.0})
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda f: gec)
    ai.load_model()
    suggestion = ai.evaluate_sentence(typed, pause_elapsed_ms=450.0)
    assert suggestion is not None
    assert suggestion.suggested_sentence == "I know what you mean."
    assert suggestion.trusted_sentence == "I know what you mean."


def test_a_model_edit_without_a_score_is_not_trusted(
    tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda f: FakeGec())
    ai.load_model()
    suggestion = ai.evaluate_sentence("I saw teh dog yesterday.", pause_elapsed_ms=450.0)
    assert suggestion is not None
    assert suggestion.suggested_sentence == "I saw the dog yesterday."
    assert suggestion.trusted_sentence == "I saw teh dog yesterday."


def test_an_edit_the_model_barely_prefers_is_dropped(
    tmp_path: Path, catalog: ModelSpec, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("typen.ai.local_model_manager.DEFAULT_GEC_MODEL_ID", catalog.model_id)
    store = _install(tmp_path, catalog)
    typed = "The build is green again."
    gec = ScoringGec("The building is green again.", {typed: -20.0, "The building is green again.": -19.0})
    ai = LocalModelManager(is_pro_entitled=True, models_dir=tmp_path, store=store, gec_factory=lambda f: gec)
    ai.load_model()
    assert ai.evaluate_sentence(typed, pause_elapsed_ms=450.0) is None


# ------------------------------------------------------------------ safety gate and workers


@pytest.mark.parametrize(
    ("original", "corrected", "ok"),
    [
        ("I recieved teh email.", "I received the email.", True),
        ("She go to school.", "She goes to school.", True),
        ("I have 3 apples.", "I have 4 apples.", False),
        ("Fine.", "This sentence has been entirely rewritten into something much longer than before.", False),
        ("Send the report to Alex tomorrow morning please.", "Hello", False),
        ("Same text.", "Same text.", False),
    ],
)
def test_safe_correction_gate(original: str, corrected: str, ok: bool) -> None:
    assert is_safe_correction(original, corrected) is ok


class _FakeLlama:
    def __init__(self, answer: str) -> None:
        self.answer = answer

    def create_chat_completion(self, **kwargs: object) -> dict[str, object]:
        return {"choices": [{"message": {"content": self.answer}}]}


def test_llm_worker_accepts_only_safe_edits(tmp_path: Path) -> None:
    model = tmp_path / "m.gguf"
    model.write_bytes(b"x")
    good = LlamaCppWorker(model, factory=lambda path: _FakeLlama('"I received the email."'))
    good.start(timeout=5)
    try:
        assert good.is_ready
        assert good.rewrite("I recieved the email.") == "I received the email."
    finally:
        good.stop()
    wild = LlamaCppWorker(model, factory=lambda path: _FakeLlama("Completely unrelated reply about something else entirely."))
    wild.start(timeout=5)
    try:
        assert wild.rewrite("I recieved the email.") is None
    finally:
        wild.stop()


def test_llm_worker_load_failure_is_reported(tmp_path: Path) -> None:
    model = tmp_path / "m.gguf"
    model.write_bytes(b"x")

    def broken(path: str) -> object:
        raise OSError("corrupt gguf")

    worker = LlamaCppWorker(model, factory=broken)
    with pytest.raises(RuntimeError, match="corrupt gguf"):
        worker.start(timeout=5)
    assert not worker.is_ready


def test_llm_models_use_gguf_kind() -> None:
    assert any(s.kind == KIND_LLM_GGUF for s in CATALOG.values())


# ------------------------------------------------------------------ settings window is IPC-only


def test_settings_window_cannot_fake_model_loading(tmp_path: Path) -> None:
    from typen.ui.settings_main import SettingsController

    ctl = SettingsController(data_dir=tmp_path, use_memory_keyring=True)
    state = ctl.get_ai_state()
    assert state["local_ai"]["daemon_online"] is False
    assert state["local_ai"]["model_loaded"] is False
    assert state["local_ai"]["active_model_id"] is None
    with pytest.raises(PermissionError):
        ctl.update_ai_settings(load_local_model=True)
    with pytest.raises(PermissionError):
        ctl.install_local_model("gec-t5-mini-int8")


# ------------------------------------------------------------------ real model (opt-in)


@pytest.mark.skipif(
    not os.environ.get("TYPEN_TEST_GEC_DIR"),
    reason="set TYPEN_TEST_GEC_DIR to a downloaded gec-t5-mini-int8 folder to run",
)
def test_real_onnx_grammar_model() -> None:
    model = OnnxGecModel.load(Path(os.environ["TYPEN_TEST_GEC_DIR"]))
    out = model.correct("She go to school every days.")
    assert out and out != "She go to school every days."
