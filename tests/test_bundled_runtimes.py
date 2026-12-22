"""Released apps must ship the on-device runtimes instead of telling users to `pip install` them."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RELEASE = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
SPEC = (ROOT / "packaging" / "typen.spec").read_text(encoding="utf-8")


def test_release_builds_install_the_runtime_extras() -> None:
    installs = re.findall(r'pip install -e "\.\[([^\]]+)\]"', RELEASE)
    platform_builds = [set(extras.split(",")) for extras in installs if "ui" in extras.split(",")]
    assert len(platform_builds) == 3, installs
    assert all({"local-ai", "speech"} <= extras for extras in platform_builds), installs


def test_spec_bundles_runtimes_and_keeps_numpy_for_them() -> None:
    for package in ("onnxruntime", "tokenizers", "kokoro_onnx", "espeakng_loader", "sounddevice"):
        assert f'"{package}"' in SPEC
    first_excludes = SPEC.split("excludes = [", 1)[1].split("]", 1)[0]
    assert '"numpy"' not in first_excludes, "numpy is needed by onnxruntime and kokoro-onnx"


def test_build_scripts_fail_without_the_runtimes() -> None:
    for script in ("build_windows_beta.ps1", "build_linux_beta.sh", "build_macos_beta.sh"):
        text = (ROOT / "packaging" / script).read_text(encoding="utf-8")
        assert "onnx" in text and "kokoro" in text and "audio" in text, script


def test_headless_check_reports_runtimes() -> None:
    from typen.launcher import runtime_report

    report = runtime_report()
    assert report == "none" or set(report.split(",")) <= {"onnx", "kokoro", "audio", "llama.cpp"}


def test_installed_app_never_asks_users_to_pip_install() -> None:
    for page in ("GeneralPage.qml", "IntelligencePage.qml"):
        text = (ROOT / "src" / "typen" / "ui" / "qml" / "pages" / page).read_text(encoding="utf-8")
        assert ".packaged" in text, f"{page} must word runtime messages differently for the installed app"
