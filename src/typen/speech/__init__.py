"""Read aloud: Kokoro neural voices with an OS-voice fallback."""

from typen.speech.engines import KokoroEngine, OsVoiceEngine, SpeechUnavailable, TtsEngine
from typen.speech.manager import SpeechManager, SpeechSettings

__all__ = [
    "KokoroEngine",
    "OsVoiceEngine",
    "SpeechManager",
    "SpeechSettings",
    "SpeechUnavailable",
    "TtsEngine",
]
