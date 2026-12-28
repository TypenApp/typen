"""Shared pytest configuration."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _hermetic_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """
    Keep tests independent of the developer machine: pin the dev-only `.env` overrides to
    empty so a real root-key override cannot leak in, and hide the grammar model that
    packaging/fetch_models.py may have put in resources/models.
    """
    monkeypatch.setenv("TYPEN_ENV_FILE", "")
    monkeypatch.setenv("TYPEN_ROOT_PUBLIC_KEY_HEX", "")
    no_models = tmp_path / "no-bundled-models"
    monkeypatch.setattr("typen.ai.model_store.BUNDLED_MODELS_DIR", no_models)
    monkeypatch.setattr("typen.daemon.app.BUNDLED_MODELS_DIR", no_models)
