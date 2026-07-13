"""
Aggregate results/transcript.json into TTS and STT metrics and emit a
ready-to-paste LaTeX table.

Usage:
    venv\\Scripts\\python summarize.py
"""

import json
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).parent
RESULTS_DIR = ROOT / "results"
TRANSCRIPT_PATH = RESULTS_DIR / "transcript.json"


def main():
    records = json.loads(TRANSCRIPT_PATH.read_text(encoding="utf-8"))
    n = len(records)

    tts_latencies = [r["tts_latency_s"] for r in records]
    tts_rtfs = [r["tts_rtf"] for r in records]
    stt_latencies = [r["stt_latency_s"] for r in records]
    stt_rtfs = [r["stt_rtf"] for r in records]
    wers = [r["word_error_rate"] for r in records]

    mean_tts_latency = mean(tts_latencies)
    mean_tts_rtf = mean(tts_rtfs)
    mean_stt_latency = mean(stt_latencies)
    mean_stt_rtf = mean(stt_rtfs)
    mean_wer = mean(wers)
    median_wer = median(wers)
    n_perfect = sum(1 for w in wers if w == 0.0)
    n_nonzero = n - n_perfect
    intelligibility = 100.0 * (1 - mean_wer)  # ASR-based intelligibility proxy, not a MOS naturalness score

    worst = sorted(records, key=lambda r: -r["word_error_rate"])[:5]

    print("=" * 70)
    print("TTS (Piper) -> STT (faster-whisper) round-trip evaluation summary")
    print("=" * 70)
    print(f"Total utterances:                 {n}")
    print(f"Mean TTS synthesis latency:       {mean_tts_latency:.3f} s (RTF {mean_tts_rtf:.3f})")
    print(f"Mean STT transcription latency:   {mean_stt_latency:.3f} s (RTF {mean_stt_rtf:.3f})")
    print(f"Mean word error rate (round-trip): {mean_wer:.3f}  (median {median_wer:.3f})")
    print(f"Perfect transcriptions (WER=0):   {n_perfect}/{n}")
    print(f"ASR-based intelligibility proxy:  {intelligibility:.1f}%  (NOT a MOS naturalness score - see README)")
    print(f"\nWorst 5 by WER:")
    for r in worst:
        print(f"  WER={r['word_error_rate']:.3f}  text={r['text']!r:55s} -> stt={r['stt_transcript']!r}")
    print("=" * 70)

    summary = {
        "n_utterances": n,
        "mean_tts_latency_s": mean_tts_latency,
        "mean_tts_rtf": mean_tts_rtf,
        "mean_stt_latency_s": mean_stt_latency,
        "mean_stt_rtf": mean_stt_rtf,
        "mean_word_error_rate": mean_wer,
        "median_word_error_rate": median_wer,
        "n_perfect_transcriptions": n_perfect,
        "n_nonzero_wer": n_nonzero,
        "asr_intelligibility_proxy_pct": intelligibility,
        "worst_5_by_wer": [
            {"text": r["text"], "stt_transcript": r["stt_transcript"], "wer": r["word_error_rate"]}
            for r in worst
        ],
    }
    (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    latex = f"""\\begin{{table}}[H]
  \\centering
  \\caption{{Speech I/O pipeline metrics: Piper TTS (\\texttt{{en\\_US-lessac-medium}})
    synthesising, and faster-whisper (\\texttt{{base}}, int8) transcribing back,
    the same 30-item curated utterance set used in Table~\\ref{{tab:router-comparison}};
    measured on the development workstation (CPU). Word error rate is a
    TTS$\\to$STT round trip against the original text, not STT on real human
    speech (see \\S\\ref{{sec:model-performance-comparison}}).}}
  \\label{{tab:speech-io-metrics}}
  \\begin{{tabular}}{{@{{}}lc@{{}}}}
    \\toprule
    \\textbf{{Metric}} & \\textbf{{Measured value}} \\\\
    \\midrule
    Mean TTS synthesis latency        & {mean_tts_latency:.3f}~s (RTF {mean_tts_rtf:.3f}) \\\\
    Mean STT transcription latency    & {mean_stt_latency:.3f}~s (RTF {mean_stt_rtf:.3f}) \\\\
    Mean word error rate (round-trip) & {mean_wer*100:.1f}\\% (median {median_wer*100:.1f}\\%) \\\\
    Perfect round-trip transcriptions & {n_perfect}/{n} \\\\
    ASR-based intelligibility proxy   & {intelligibility:.1f}\\% \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""
    (RESULTS_DIR / "table_speech.tex").write_text(latex, encoding="utf-8")
    print(f"\nWrote {RESULTS_DIR / 'summary.json'} and {RESULTS_DIR / 'table_speech.tex'}")


if __name__ == "__main__":
    main()
