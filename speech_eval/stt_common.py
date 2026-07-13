"""
faster-whisper STT wrapper. Thesis names "whisper.cpp (tiny/base, quantised)"
(final_book/chapters/ch3_design_implementation.tex:239-241); this evaluation
uses faster-whisper's "base" model with int8 quantization (CTranslate2
backend) as a close, commonly-used equivalent - not literally whisper.cpp,
but the same underlying Whisper "base" weights at the same quantization
level, running on CPU.
"""

import time

from faster_whisper import WhisperModel

_model = None


def get_model():
    global _model
    if _model is None:
        _model = WhisperModel("base", device="cpu", compute_type="int8")
    return _model


def transcribe(wav_path):
    """Returns (text, elapsed_s). temperature=0.0 (a single float, not the
    default fallback list) forces pure greedy decoding for determinism,
    matching the temperature=0 convention used in vlm_eval/router_eval."""
    model = get_model()
    start = time.perf_counter()
    segments, _info = model.transcribe(str(wav_path), language="en", temperature=0.0)
    text = " ".join(seg.text for seg in segments).strip()
    elapsed = time.perf_counter() - start
    return text, elapsed
