"""
Piper TTS wrapper. Thesis names "Piper" (VITS-based, CPU-only) as the TTS
choice (final_book/chapters/ch3_design_implementation.tex:242-244) but does
not name a specific voice model; this evaluation uses en_US-lessac-medium,
a standard, widely-used Piper voice, and states that choice explicitly.
"""

import time
import wave
from pathlib import Path

from piper import PiperVoice

ROOT = Path(__file__).parent
VOICE_MODEL = ROOT / "models" / "piper" / "en_US-lessac-medium.onnx"

_voice = None


def get_voice():
    global _voice
    if _voice is None:
        _voice = PiperVoice.load(str(VOICE_MODEL))
    return _voice


def synthesize(text, out_wav_path):
    """Returns (elapsed_s, audio_duration_s)."""
    voice = get_voice()
    start = time.perf_counter()
    with wave.open(str(out_wav_path), "wb") as wav_file:
        voice.synthesize_wav(text, wav_file)
    elapsed = time.perf_counter() - start

    with wave.open(str(out_wav_path), "rb") as w:
        duration = w.getnframes() / w.getframerate()

    return elapsed, duration
