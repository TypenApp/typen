"""
Downloadable speech models. Kept apart from the AI model catalogue so the Intelligence page
never offers to "load" a voice as a rewrite model; installs still go through `ModelStore`
(HTTPS only, every file pinned by SHA-256).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from typen.ai.model_catalog import ModelFile, ModelSpec

KIND_TTS_KOKORO: Final[str] = "tts-kokoro"
KOKORO_MODEL_ID: Final[str] = "tts-kokoro-82m-int8"

_KOKORO_RELEASE: Final[str] = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

KOKORO_MODEL_FILE: Final[str] = "kokoro-v1.0.int8.onnx"
# What Kokoro loads at start-up: a small archive Typen rebuilds from the voices on disk.
KOKORO_VOICES_FILE: Final[str] = "voices.npz"
# The single 28 MB file earlier Typen versions downloaded (every voice in one archive).
LEGACY_VOICES_FILE: Final[str] = "voices-v1.0.bin"

# Voices are separate ~0.5 MB files: `<models>/tts-kokoro-voices/<voice id>.bin`.
KOKORO_VOICES_DIR_ID: Final[str] = "tts-kokoro-voices"
VOICES_BASE_URL: Final[str] = "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/main/voices"
VOICES_LISTING_URL: Final[str] = "https://huggingface.co/api/models/onnx-community/Kokoro-82M-v1.0-ONNX/tree/main/voices"
VOICE_FILE_BYTES: Final[int] = 510 * 1 * 256 * 4  # float32 style table, 510 x 1 x 256
VOICE_SHAPE: Final[tuple[int, int, int]] = (510, 1, 256)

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
        ),
    )
}


@dataclass(frozen=True, slots=True)
class VoiceFile:
    """One downloadable voice: its id and the SHA-256 / size its file must have."""

    voice_id: str
    sha256: str
    size: int = VOICE_FILE_BYTES

    @property
    def url(self) -> str:
        return f"{VOICES_BASE_URL}/{self.voice_id}.bin"


# One female and one male voice per accent: Sarah and Puck (American), Isabella and Daniel
# (British). They are downloaded together with the model; every other English voice is an
# optional download.
STARTER_VOICES: Final[tuple[VoiceFile, ...]] = (
    VoiceFile("af_sarah", "4409fbc125afabacc615d94db5398d847006a737b0247d6892b7a9a0007a2f0a"),
    VoiceFile("am_puck", "fcf73c989033e9233e0b98713eca600c8c74dcc1614b37009d5450ff4a2274a0"),
    VoiceFile("bf_isabella", "3754352c4aaa46d17f27654ab7518d65b62ad6163a0f55a5f4330c2da2c4e94f"),
    VoiceFile("bm_daniel", "6b3194bbceffb746733cbc22c8f593dd44e401a71d53895a2dca891bc595a1e8"),
)
STARTER_IDS: Final[frozenset[str]] = frozenset(v.voice_id for v in STARTER_VOICES)
STARTER_BY_ID: Final[dict[str, VoiceFile]] = {v.voice_id: v for v in STARTER_VOICES}

# The voices shown next to Auto until the user picks their own favourites.
DEFAULT_FAVOURITES: Final[tuple[str, ...]] = tuple(v.voice_id for v in STARTER_VOICES)
MAX_FAVOURITES: Final[int] = 12


def parse_favourites(raw: str | None) -> tuple[str, ...]:
    """'af_sarah, bm_daniel' -> ('af_sarah', 'bm_daniel'): English voice ids only, no repeats."""
    ids = [part.strip().lower() for part in (raw or "").split(",")]
    return tuple(dict.fromkeys(v for v in ids if is_english_voice_id(v)))[:MAX_FAVOURITES]

# English regions that use British spelling and pronunciation for voice selection.
BRITISH_REGIONS: Final[frozenset[str]] = frozenset({"GB", "UK", "AU", "NZ", "IE", "ZA", "NG", "IN"})

# American / British English voices only: 'af_nova', 'bm_lewis'. Other languages are not offered.
_ENGLISH_VOICE = re.compile(r"^[ab][fm]_[a-z]+$")


def is_english_voice_id(voice_id: str) -> bool:
    return bool(_ENGLISH_VOICE.match(voice_id))


def lang_for_region(region: str | None) -> str:
    """'GB' / 'en-GB' / 'AU' -> 'en-gb'; everything else -> 'en-us'."""
    code = (region or "").upper().replace("EN-", "").replace("EN_", "")
    return "en-gb" if code in BRITISH_REGIONS else "en-us"


def default_voice_for(lang: str) -> str:
    return "bf_isabella" if lang == "en-gb" else "af_sarah"


def voice_lang(voice_id: str) -> str:
    """Kokoro voice ids start with 'b' for British and 'a' for American."""
    return "en-gb" if voice_id[:1] == "b" else "en-us"


def voice_gender(voice_id: str) -> str:
    return "male" if voice_id[1:2] == "m" else "female"


def voice_label(voice_id: str) -> str:
    """'bf_emma' -> 'Emma (British, female)'."""
    name = voice_id.split("_", 1)[-1].replace("_", " ").title()
    accent = "British" if voice_lang(voice_id) == "en-gb" else "American"
    return f"{name} ({accent}, {voice_gender(voice_id)})"
