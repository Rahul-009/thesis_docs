"""
Run the 30-item test_set.json through TTS (Piper) -> STT (faster-whisper),
recording latency/RTF for each stage and Word Error Rate of the round trip.

Usage:
    venv\\Scripts\\python run_pipeline.py
"""

import json
from pathlib import Path

from tts_common import synthesize
from stt_common import transcribe
from wer import word_error_rate

ROOT = Path(__file__).parent
TEST_SET_PATH = ROOT / "test_set.json"
RESULTS_DIR = ROOT / "results"
AUDIO_DIR = RESULTS_DIR / "audio"


def main():
    AUDIO_DIR.mkdir(parents=True, exist_ok=True)
    items = json.loads(TEST_SET_PATH.read_text(encoding="utf-8"))["items"]
    records = []

    print(f"Running {len(items)} utterances through TTS -> STT...\n")
    for i, item in enumerate(items, 1):
        text = item["text"]
        wav_path = AUDIO_DIR / f"{item['id']:02d}.wav"

        tts_elapsed, duration = synthesize(text, wav_path)
        stt_text, stt_elapsed = transcribe(wav_path)
        wer = word_error_rate(text, stt_text)

        rec = {
            "id": item["id"],
            "text": text,
            "audio_file": wav_path.name,
            "audio_duration_s": round(duration, 3),
            "tts_latency_s": round(tts_elapsed, 3),
            "tts_rtf": round(tts_elapsed / duration, 4) if duration else None,
            "stt_transcript": stt_text,
            "stt_latency_s": round(stt_elapsed, 3),
            "stt_rtf": round(stt_elapsed / duration, 4) if duration else None,
            "word_error_rate": round(wer, 4),
        }
        records.append(rec)

        flag = "  <-- WER>0" if wer > 0 else ""
        print(f"[{i:2d}/{len(items)}] text={text!r}")
        print(f"           TTS {tts_elapsed:.2f}s (RTF {rec['tts_rtf']:.3f})  "
              f"STT {stt_elapsed:.2f}s (RTF {rec['stt_rtf']:.3f})  "
              f"WER {wer:.3f}{flag}")
        print(f"           STT transcript: {stt_text!r}")

    out_path = RESULTS_DIR / "transcript.json"
    out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"\nSaved raw transcript to {out_path}")
    print("Next: run summarize.py for the metrics.")


if __name__ == "__main__":
    main()
