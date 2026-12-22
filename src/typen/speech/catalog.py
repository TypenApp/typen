"""
Downloadable speech models. Kept apart from the AI model catalogue so the Intelligence page
never offers to "load" a voice as a rewrite model; installs still go through `ModelStore`
(HTTPS only, every file pinned by SHA-256).
"""

from __future__ import annotations

from typing import Final

from typen.ai.model_catalog import ModelFile, ModelSpec

KIND_TTS_KOKORO: Final[str] = "tts-kokoro"
KOKORO_MODEL_ID: Final[str] = "tts-kokoro-82m-int8"

_KOKORO_RELEASE: Final[str] = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

KOKORO_MODEL_FILE: Final[str] = "kokoro-v1.0.int8.onnx"
KOKORO_VOICES_FILE: Final[str] = "voices-v1.0.bin"

SPEECH_CATALOG: Final[dict[str, ModelSpec]] = {
    KOKORO_MODEL_ID: ModelSpec(
        model_id=KOKORO_MODEL_ID,
        kind=KIND_TTS_KOKORO,
        title="Kokoro natural voice (82M, int8)",
        description=(
            "Open-weight neural text-to-speech with British and American voices. "
            "Runs on the CPU with ONNX Runtime; nothing you read is sent anywhere."
        ),
        license="Apache-2.0",
        min_ram_mb=2048,
        files=(
            ModelFile(
                KOKORO_MODEL_FILE,
                f"{_KOKORO_RELEASE}/{KOKORO_MODEL_FILE}",
                "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
                92_361_271,
            ),
            ModelFile(
                KOKORO_VOICES_FILE,
                f"{_KOKORO_RELEASE}/{KOKORO_VOICES_FILE}",
                "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
                28_214_398,
            ),
        ),
    )
}

# Kokoro voice ids by English region. The first entry is the default for that region.
KOKORO_VOICES: Final[dict[str, tuple[tuple[str, str], ...]]] = {
    "en-gb": (
        ("bf_emma", "Emma (British, female)"),
        ("bm_george", "George (British, male)"),
        ("bf_isabella", "Isabella (British, female)"),
        ("bm_lewis", "Lewis (British, male)"),
        ("bf_alice", "Alice (British, female)"),
        ("bm_daniel", "Daniel (British, male)"),
    ),
    "en-us": (
        ("af_heart", "Heart (American, female)"),
        ("am_michael", "Michael (American, male)"),
        ("af_bella", "Bella (American, female)"),
        ("am_fenrir", "Fenrir (American, male)"),
        ("af_nicole", "Nicole (American, female)"),
        ("am_puck", "Puck (American, male)"),
    ),
}

# English regions that use British spelling and pronunciation for voice selection.
BRITISH_REGIONS: Final[frozenset[str]] = frozenset({"GB", "UK", "AU", "NZ", "IE", "ZA", "NG", "IN"})


def lang_for_region(region: str | None) -> str:
    """'GB' / 'en-GB' / 'AU' -> 'en-gb'; everything else -> 'en-us'."""
    code = (region or "").upper().replace("EN-", "").replace("EN_", "")
    return "en-gb" if code in BRITISH_REGIONS else "en-us"


def default_voice_for(lang: str) -> str:
    return KOKORO_VOICES.get(lang, KOKORO_VOICES["en-us"])[0][0]


def voice_lang(voice_id: str) -> str:
    """Kokoro voice ids start with 'b' for British and 'a' for American."""
    return "en-gb" if voice_id[:1] == "b" else "en-us"


def all_voice_ids() -> list[str]:
    return [vid for voices in KOKORO_VOICES.values() for vid, _ in voices]
