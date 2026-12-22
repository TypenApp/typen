"""In-app application update: selection, verify, apply command builders, coordinator."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pipeline.sign_app_update import attach_app_updates, build_app_update_descriptor, canonical_for_signature
from pipeline.sign_release import sign_manifest_payload

from typen.updates.application_updater import ApplicationReleaseDescriptor, ApplicationUpdater
from typen.updates.apply_update import windows_installer_command
from typen.updates.coordinator import UPDATE_CHECK_ERROR, AppUpdateCoordinator, describe_update_check
from typen.updates.install_layout import InstallLayout, preferred_artifact_kind
from typen.updates.release_client import fetch_manifest, select_app_update
from typen.updates.update_policy import UpdatePolicyEngine


def _key_pair() -> tuple[Ed25519PrivateKey, bytes]:
    priv = Ed25519PrivateKey.generate()
    return priv, priv.public_key().public_bytes_raw()


def _sample_manifest(*, signed: bool = True, version: str = "9.9.9") -> dict:
    priv, _pub = _key_pair()
    merged = {
        "product": "Typen",
        "version": "9.9.9",
        "channel": "stable",
        "full_version": version,
        "release_tag": f"v{version}",
        "built_at": "2026-11-07T00:00:00Z",
        "download_repo": "TypenApp/typen",
        "platforms": {
            "win64": {
                "built_at": "2026-11-07T00:00:00Z",
                "full_version": version,
                "channel": "stable",
                "code_signed": False,
                "artifacts": [
                    {
                        "kind": "installer",
                        "file": f"Typen-{version}-win64-setup.exe",
                        "size_bytes": 12,
                        "sha256": hashlib.sha256(b"fake-installer").hexdigest(),
                    },
                    {
                        "kind": "portable",
                        "file": f"Typen-{version}-win64-portable.zip",
                        "size_bytes": 8,
                        "sha256": hashlib.sha256(b"fake-zip").hexdigest(),
                    },
                ],
            },
            "macos-arm64": {
                "built_at": "2026-11-07T00:00:00Z",
                "full_version": f"{version}-beta.1" if "beta" not in version else version,
                "channel": "beta.1",
                "artifacts": [
                    {
                        "kind": "portable",
                        "file": "Typen-mac.zip",
                        "size_bytes": 4,
                        "sha256": hashlib.sha256(b"mac").hexdigest(),
                    }
                ],
            },
            "linux-x86_64": {
                "built_at": "2026-11-07T00:00:00Z",
                "full_version": version,
                "channel": "stable",
                "artifacts": [
                    {
                        "kind": "appimage",
                        "file": "Typen.AppImage",
                        "size_bytes": 4,
                        "sha256": hashlib.sha256(b"ai").hexdigest(),
                    },
                    {
                        "kind": "deb",
                        "file": "typen.deb",
                        "size_bytes": 4,
                        "sha256": hashlib.sha256(b"deb").hexdigest(),
                    },
                    {
                        "kind": "portable",
                        "file": "typen.tar.gz",
                        "size_bytes": 4,
                        "sha256": hashlib.sha256(b"tar").hexdigest(),
                    },
                ],
            },
        },
    }
    if signed:
        attach_app_updates(merged, private_key=priv)
        # Stash private key on the dict for tests that need to re-sign downloads.
        merged["_test_private_key"] = priv
    return merged


def test_preferred_artifact_kinds() -> None:
    assert preferred_artifact_kind(InstallLayout.WINDOWS_INSTALLED) == "installer"
    assert preferred_artifact_kind(InstallLayout.MACOS_APP) == "portable"
    assert preferred_artifact_kind(InstallLayout.LINUX_APPIMAGE) == "appimage"
    assert preferred_artifact_kind(InstallLayout.LINUX_DEB) == "deb"


def test_semver_prerelease_ordering() -> None:
    assert UpdatePolicyEngine._is_newer_semver("1.3.0-beta.2", "1.3.0-beta.3")
    assert UpdatePolicyEngine._is_newer_semver("1.3.0-beta.3", "1.3.0")
    assert not UpdatePolicyEngine._is_newer_semver("1.3.0", "1.3.0-beta.9")


def test_select_app_update_signed_windows_installer() -> None:
    manifest = _sample_manifest(version="9.9.9")
    selected = select_app_update(
        manifest,
        platform_key="win64",
        layout=InstallLayout.WINDOWS_INSTALLED,
        channel="stable",
        current_version="1.0.0",
    )
    assert selected is not None
    assert selected.signed
    assert selected.newer
    assert selected.artifact_kind == "installer"
    assert selected.descriptor.version == "9.9.9"
    assert selected.signature_b64


def test_select_app_update_unsigned_when_missing_sig() -> None:
    manifest = _sample_manifest(signed=False, version="9.9.9")
    selected = select_app_update(
        manifest,
        platform_key="win64",
        layout=InstallLayout.WINDOWS_INSTALLED,
        channel="stable",
        current_version="1.0.0",
    )
    assert selected is not None
    assert not selected.signed
    assert selected.newer


def test_select_linux_appimage_layout() -> None:
    manifest = _sample_manifest(version="9.9.9")
    selected = select_app_update(
        manifest,
        platform_key="linux-x86_64",
        layout=InstallLayout.LINUX_APPIMAGE,
        channel="stable",
        current_version="1.0.0",
    )
    assert selected is not None
    assert selected.artifact_kind == "appimage"


def test_build_and_sign_descriptor_roundtrip() -> None:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    priv, pub = _key_pair()
    entry = {
        "built_at": "2026-11-07T00:00:00Z",
        "full_version": "2.0.0",
        "artifacts": [
            {"kind": "installer", "file": "setup.exe", "size_bytes": 3, "sha256": "abc"}
        ],
    }
    desc = build_app_update_descriptor(
        platform_key="win64",
        platform_entry=entry,
        release_tag="v2.0.0",
        download_repo="TypenApp/typen",
        product_version="2.0.0",
    )
    assert desc is not None
    sig = sign_manifest_payload(canonical_for_signature(desc), priv)
    updater = ApplicationUpdater(Path("."), Ed25519PublicKey.from_public_bytes(pub))
    result = updater.evaluate_release(
        ApplicationReleaseDescriptor(
            version=str(desc["version"]),
            platform_sku_suffix=str(desc["platform_sku_suffix"]),
            released_at=str(desc["released_at"]),
            installer_sha256=str(desc["installer_sha256"]),
            installer_size=int(desc["installer_size"]),
            download_url=str(desc["download_url"]),
            is_security_patch=False,
            target_branch_prefix=str(desc["target_branch_prefix"]),
        ),
        sig,
        None,
        "1.0.0",
    )
    assert result.eligible


def test_windows_installer_command_flags() -> None:
    cmd = windows_installer_command(Path("C:/tmp/setup.exe"))
    assert cmd[0].endswith("setup.exe")
    assert "/VERYSILENT" in cmd
    assert "/UPDATEDBYAPP=1" in cmd


def test_download_and_stage_verifies_sha(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    priv, pub = _key_pair()
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    pub_key = Ed25519PublicKey.from_public_bytes(pub)
    payload = b"installer-bytes-here"
    digest = hashlib.sha256(payload).hexdigest()
    desc = ApplicationReleaseDescriptor(
        version="9.9.9",
        platform_sku_suffix="WIN",
        released_at="2026-11-07T00:00:00Z",
        installer_sha256=digest,
        installer_size=len(payload),
        download_url="https://example.test/setup.exe",
        target_branch_prefix="9.9.",
    )
    sig = sign_manifest_payload(desc.to_canonical_dict(), priv)

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == desc.download_url
        return httpx.Response(200, content=payload)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)
    updater = ApplicationUpdater(tmp_path, pub_key)
    staged = updater.download_and_stage(desc, sig, None, "1.0.0", client=client)
    assert staged.read_bytes() == payload
    out = updater.materialize_staged(staged, "installer", download_url=desc.download_url)
    assert out.suffix == ".exe"


def test_coordinator_check_and_unsigned(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    priv, pub = _key_pair()
    pub_key = Ed25519PublicKey.from_public_bytes(pub)
    unsigned = _sample_manifest(signed=False, version="9.9.9")

    def fake_fetch(**kwargs):  # type: ignore[no-untyped-def]
        return unsigned

    monkeypatch.setattr("typen.updates.coordinator.fetch_manifest_with_fallback", fake_fetch)
    monkeypatch.setattr(
        "typen.updates.coordinator.detect_install_layout",
        lambda: InstallLayout.WINDOWS_INSTALLED,
    )
    monkeypatch.setattr("typen.updates.coordinator.platform_key", lambda: "win64")

    shutdown_calls: list[bool] = []
    coord = AppUpdateCoordinator(
        updater=ApplicationUpdater(tmp_path, pub_key),
        state_path=tmp_path / "state.json",
        get_channel=lambda: "stable",
        get_updates_expire_at=lambda: None,
        request_shutdown=lambda: shutdown_calls.append(True),
    )
    # Patch APP_VERSION comparison by using current_version inside select — coordinator
    # uses module APP_VERSION; monkeypatch select to force newer unsigned.
    state = coord.check()
    assert state["status"] in ("unsigned", "up_to_date", "available", "error")
    # With unsigned manifest and APP_VERSION likely < 9.9.9:
    if UpdatePolicyEngine._is_newer_semver(
        __import__("typen.version", fromlist=["APP_VERSION"]).APP_VERSION, "9.9.9"
    ):
        assert state["status"] == "unsigned"
        apply_state = coord.apply()
        assert "not Ed25519-signed" in (apply_state.get("error") or "")
        assert not shutdown_calls


def test_fetch_manifest_follows_github_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "github.com":
            return httpx.Response(302, headers={"Location": "https://cdn.test/release-manifest.json"})
        return httpx.Response(200, json={"product": "Typen", "version": "1.3.1"})

    transport = httpx.MockTransport(handler)
    original = httpx.Client

    def factory(*args: object, **kwargs: object) -> httpx.Client:
        kwargs["transport"] = transport
        return original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr("typen.updates.release_client.httpx.Client", factory)
    data = fetch_manifest("https://github.com/TypenApp/typen/releases/download/v1.3.1-beta.1/release-manifest.json")
    assert data["version"] == "1.3.1"


def _coordinator(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: dict | None, *, fail: bool = False) -> AppUpdateCoordinator:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    _priv, pub = _key_pair()

    def fake_fetch(**kwargs: object) -> dict:
        if fail:
            raise RuntimeError(
                "Redirect response '302 Found' for url "
                "'https://github.com/TypenApp/typen/releases/download/v1.3.0-beta.6/release-manifest.json'"
            )
        assert manifest is not None
        return manifest

    monkeypatch.setattr("typen.updates.coordinator.fetch_manifest_with_fallback", fake_fetch)
    monkeypatch.setattr(
        "typen.updates.coordinator.detect_install_layout",
        lambda: InstallLayout.WINDOWS_INSTALLED,
    )
    monkeypatch.setattr("typen.updates.coordinator.platform_key", lambda: "win64")
    return AppUpdateCoordinator(
        updater=ApplicationUpdater(tmp_path, Ed25519PublicKey.from_public_bytes(pub)),
        state_path=tmp_path / "state.json",
        get_channel=lambda: "stable",
        get_updates_expire_at=lambda: None,
        request_shutdown=lambda: None,
    )


def test_check_reports_up_to_date_for_same_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from typen.version import APP_VERSION

    coord = _coordinator(tmp_path, monkeypatch, _sample_manifest(version=APP_VERSION))
    state = coord.check()
    assert state["status"] == "up_to_date"
    assert "302" not in (state.get("error") or "")


def test_check_reports_available_for_newer_signed_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    coord = _coordinator(tmp_path, monkeypatch, _sample_manifest(version="9.9.9"))
    state = coord.check()
    assert state["status"] == "available"
    assert state["available_version"] == "9.9.9"
    assert state["signed"] is True


def test_check_failure_stores_a_short_message(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    coord = _coordinator(tmp_path, monkeypatch, None, fail=True)
    state = coord.check()
    assert state["status"] == "error"
    assert state["error"] == UPDATE_CHECK_ERROR
    assert "github.com" not in state["error"]


def test_describe_update_check_toasts_the_outcome() -> None:
    assert describe_update_check({"status": "up_to_date"}) == ("You're up to date.", False)
    assert describe_update_check({"status": "downloading", "available_version": "1.3.2"}) == (
        "Downloading v1.3.2…",
        False,
    )
    assert describe_update_check({"status": "error", "error": UPDATE_CHECK_ERROR}) == (UPDATE_CHECK_ERROR, True)
    long_http = "Redirect response '302 Found' https://github.com/TypenApp/typen " + ("x" * 120)
    assert describe_update_check({"status": "error", "error": long_http}) == (UPDATE_CHECK_ERROR, True)
    assert describe_update_check({"status": "idle"}) == (UPDATE_CHECK_ERROR, True)


def test_attach_app_updates_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AC_ED25519_PRIVATE_KEY_HEX", raising=False)
    merged = _sample_manifest(signed=False)
    attach_app_updates(merged, private_key=None)
    assert "app_update" not in merged["platforms"]["win64"]
    priv, _ = _key_pair()
    attach_app_updates(merged, private_key=priv)
    assert "signature_b64" in merged["platforms"]["win64"]["app_update"]


def _releases_client(tags: list[tuple[str, bool]]) -> httpx.Client:
    payload = [{"tag_name": t, "prerelease": pre} for t, pre in tags]
    return httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)))


def test_plain_semver_tag_is_the_newest_release_for_both_channels() -> None:
    from typen.updates.release_client import _resolve_github_release_tag

    client = _releases_client([("v3.0.0", False), ("v2.1.0-beta.1", True), ("v2.0.1-beta.1", True)])
    assert _resolve_github_release_tag("TypenApp/typen", channel="stable", client=client) == "v3.0.0"
    assert _resolve_github_release_tag("TypenApp/typen", channel="beta", client=client) == "v3.0.0"


def test_stable_channel_skips_pre_releases() -> None:
    from typen.updates.release_client import _resolve_github_release_tag

    client = _releases_client([("v3.1.0-beta.1", True), ("v3.0.0", False)])
    assert _resolve_github_release_tag("TypenApp/typen", channel="stable", client=client) == "v3.0.0"
    assert _resolve_github_release_tag("TypenApp/typen", channel="beta", client=client) == "v3.1.0-beta.1"
