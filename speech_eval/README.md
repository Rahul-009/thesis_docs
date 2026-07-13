# Speech I/O evaluation (STT + TTS)

Self-contained evaluation of the thesis's named speech components: Piper
(TTS) and whisper.cpp/faster-whisper (STT) (`final_book/chapters/ch3_design_implementation.tex:239-244`).
No dedicated STT/TTS metrics table existed anywhere in the thesis before
this - this is a new addition, not a placeholder being filled in, following
the same "build a real harness, measure it, report honestly" approach as
`vlm_eval/` and `router_eval/`.

## Why a TTS -> STT round trip, and what it does and doesn't measure

There is no real human voice recording available for this evaluation (no
microphone data, no case-study participants). The methodology used instead:
synthesize each of the 30 test utterances with Piper, then transcribe the
resulting audio with faster-whisper, and score the transcription against
the original text with Word Error Rate (WER).

This **does** give real, direct measurements of:
- TTS synthesis latency and real-time factor (RTF) - genuinely measured, no caveat needed.
- STT transcription latency and RTF on real synthesized audio - genuinely measured.
- Whether the *content* survives the round trip (WER) - a legitimate,
  widely-used automated proxy for TTS intelligibility (how recoverable the
  spoken content is), and simultaneously a real measurement of STT accuracy
  on this specific (synthetic) audio.

This does **not** give:
- STT word error rate on real human speech (accents, prosody, mic noise,
  room acoustics, disfluencies) - synthetic TTS audio is generally cleaner
  and more consistent than real speech, so these WER numbers should be read
  as an **optimistic lower bound** on real-world STT error, not a
  prediction of it (same framing used for the CPU/GPU latency figures in
  `vlm_eval/`).
- TTS naturalness / Mean Opinion Score (MOS). A MOS study requires human
  listeners rating audio on a Likert scale - genuinely listening to
  synthesized speech is not something this evaluation (or the author,
  acting as automated tooling here) can substitute for by reading a
  transcript, unlike the VLM relevance grading in `vlm_eval/`, which *is*
  a text-reading task. No MOS number is reported or fabricated; a real
  listening study remains future work.

## Layout

- `test_set.json` - the same 30 utterances as `router_eval/test_set.json` (text only).
- `models/piper/en_US-lessac-medium.{onnx,onnx.json}` - the Piper voice used
  (the thesis names "Piper" but no specific voice model; this is a standard,
  widely-used one, chosen explicitly here).
- `tts_common.py` / `stt_common.py` - thin wrappers (Piper Python API /
  faster-whisper `base` model, int8, CPU, `temperature=0.0` for
  deterministic decoding).
- `wer.py` - pure-Python word-level Levenshtein WER, no external dependency.
- `smoke_test.py` - 3 utterances, run first to sanity-check the pipeline.
- `run_pipeline.py` - runs all 30, writes `results/transcript.json` (+ audio
  files in `results/audio/`).
- `summarize.py` - aggregates into `results/summary.json` + `results/table_speech.tex`.

## Rerunning

```
cd speech_eval
python -m venv venv                                          # first time only
venv\Scripts\python -m pip install faster-whisper piper-tts
venv\Scripts\python -m piper.download_voices en_US-lessac-medium --download-dir models/piper

venv\Scripts\python smoke_test.py
venv\Scripts\python run_pipeline.py
venv\Scripts\python summarize.py
```

Note: on first run, faster-whisper downloads the `base` model from Hugging
Face. If you hit an `SSL_CERT_FILE`-related `FileNotFoundError` pointing at
a path that no longer exists (e.g. a removed Anaconda install), that env var
is stale system state, not a real certificate problem - point it at a valid
bundle instead of disabling verification, e.g.:
`SSL_CERT_FILE=$(venv/Scripts/python -c "import certifi;print(certifi.where())")`

## Measured results (2026-07-12 run, development workstation)

| Metric | Value |
|---|---|
| Mean TTS synthesis latency | 0.097 s (RTF 0.060 - ~17x faster than real-time) |
| Mean STT transcription latency | 0.888 s (RTF 0.613) |
| Mean word error rate (round-trip) | 11.4% (median 0.0%) |
| Perfect round-trip transcriptions | 24/30 |
| ASR-based intelligibility proxy | 88.6% |

### Finding: "stop" alone is misrecognized, deterministically

The single-word utterance **"stop"** was synthesized by Piper and
transcribed by faster-whisper as **"Top"** - a complete miss (WER 1.0) on
the single most safety-critical command in the entire system. This was
re-run with `temperature=0.0` (forcing deterministic greedy decoding, no
fallback sampling) and reproduced identically both times - this is not
noise or a one-off sampling artifact, it is a repeatable failure mode of
this specific STT configuration on this specific short, low-context
utterance. Every *other* stop-related phrasing tested ("halt right there",
"cancel that, stop now") was transcribed correctly or near-correctly
(`"halt right there"` -> `"hold right there"`, WER 0.33, but still contains
a stop-adjacent word an intent classifier could plausibly still catch).

This is a genuine, reportable, safety-relevant result: it directly and
concretely motivates the "Stop-path hardening" future-work item already
identified in Chapter 8 (`ch8_conclusion_future.tex:143-146`, "a redundant,
always-on keyword spotter for the `stop` command that bypasses the LLM
entirely") - this evaluation is real empirical evidence that STT-in-the-loop
is not reliable enough for the single word "stop" alone to be trusted as the
only path to stopping the wheelchair, reinforcing why that hardening item
matters rather than being a nice-to-have.

### Other non-zero-WER cases (real transcription substitutions, not gibberish)

- `"wheel me to the bathroom please"` -> `"We'll meet to the bathroom please."` (WER 0.33)
- `"halt right there"` -> `"Hold right there."` (WER 0.33)
- `"tell me a joke"` -> `"Tell me the joke."` (WER 0.25)
- `"remember this spot as the office"` -> `"Remember this spot is the office."` (WER 0.17)
- `"asdkj random gibberish"` -> `"Ask to run to gibberish."` (WER 1.33 - expected; this item is
  deliberately not real English and is included as an edge case, not a
  representative command)

## Honest limitations of this measurement

1. TTS->STT round trip on synthetic speech, not STT on real human voices -
   see framing above; treat WER as an optimistic lower bound.
2. No TTS naturalness/MOS score - requires a human listening study, not
   performed, not fabricated.
3. Single voice model (`en_US-lessac-medium`), single Whisper size (`base`,
   int8) - the thesis says "tiny/base" and doesn't pin an exact
   quantization; other choices would likely shift the numbers.
4. Measured on the development workstation, not the Pi 5 target (same
   caveat as `vlm_eval/`'s workstation-vs-Pi5 latency gap) - no on-device
   run has been done for speech yet.
5. Single pass, 30 self-authored utterances (reused from `router_eval/`),
   not a statistically powered or independently validated set.
