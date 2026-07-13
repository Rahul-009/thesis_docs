"""Run before run_pipeline.py. Exercises tts_common/stt_common on 3 utterances."""

from pathlib import Path

from tts_common import synthesize
from stt_common import transcribe
from wer import word_error_rate

ROOT = Path(__file__).parent
TMP_DIR = ROOT / "results" / "audio"
TMP_DIR.mkdir(parents=True, exist_ok=True)

CASES = ["take me to the kitchen", "stop", "what's the capital of France"]

if __name__ == "__main__":
    print("Smoke-testing TTS -> STT round trip\n")
    for i, text in enumerate(CASES, 1):
        wav_path = TMP_DIR / f"smoke_{i}.wav"
        tts_elapsed, duration = synthesize(text, wav_path)
        stt_text, stt_elapsed = transcribe(wav_path)
        wer = word_error_rate(text, stt_text)
        print(f"[{i}] text={text!r}")
        print(f"    TTS: {tts_elapsed:.2f}s synth, {duration:.2f}s audio (RTF={tts_elapsed/duration:.3f})")
        print(f"    STT: {stt_elapsed:.2f}s transcribe (RTF={stt_elapsed/duration:.3f}) -> {stt_text!r}")
        print(f"    WER: {wer:.3f}\n")
    print("If these look reasonable, run run_pipeline.py for the full 30-item set.")
