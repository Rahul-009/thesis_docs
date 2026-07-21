# End-to-end pipeline evaluation + live demo (S4.2.4 / `tab:pipeline-metrics`)

Measures the four AI components together, as the deployed system actually
chains them, rather than in isolation: **input (voice or text) -> STT (only
if input was voice) -> router -> VLM (only for `intent="vlm_query"`) ->
response, emitted as both text and synthesized speech**. This matches the
architecture in `final_book/PLAN.md` and Chapter 3 of the thesis (the
safety-critical navigation stack is untouched by any of this - everything
here lives inside the best-effort AI process group described in
`ch3_design_implementation.tex` S3.3).

## Reuse, not reimplementation

Every stage calls the exact same code already used by the three
per-component evaluations - nothing here is a second implementation of
router/VLM/TTS/STT logic:

- `router_eval/router_common.py` -> `call_router`, `load_semantic_map`, `normalize_destination`
- `router_eval/eval_router.py` -> `grade_item`
- `vlm_eval/eval_moondream.py` -> `query_moondream`, `grade_open`, `grade_presence`
- `speech_eval/tts_common.py` -> `synthesize` (Piper)
- `speech_eval/stt_common.py` -> `transcribe` (faster-whisper)
- `speech_eval/wer.py` -> `word_error_rate`

`pipeline_common.py` imports all of the above via a `sys.path` bootstrap
(no copy-pasting) and adds the one piece that doesn't exist elsewhere:
`synthesize_response_text()`, which turns a router decision (+ VLM answer,
if any) into the wheelchair's reply. **That wording is an
evaluation-harness stand-in, not literal production output** - in the real
system, navigation status ("arriving at the bedroom", "path blocked") comes
from Nav2 goal feedback and chat replies come from the same Qwen2.5 model in
freeform mode (`ch3_design_implementation.tex` S3.4.3/S7.3), neither of
which this harness re-implements. It exists so every branch demonstrably
produces both a text and a spoken response, and so `demo.py` has something
concrete to say out loud.

## Layout

- `pipeline_common.py` - `sys.path` bootstrap + `synthesize_response_text()` + `run_pipeline_item()` (the one function both `eval_pipeline.py` and `smoke_test.py` use).
- `test_set.json` - 13 self-authored items: 8 `vlm_query` (reusing images already in `vlm_eval/images/` and the same open/presence grading fields as `vlm_eval/qa_set.json`) + 5 non-VLM (navigate x2, stop, chat, out-of-map navigate) that exercise the STT->router->TTS branch without the VLM stage. Deliberately smaller than the dedicated per-component sets - this set exists to measure the full loop together, not to re-prove per-component accuracy already covered by `router_eval`/`vlm_eval`/`speech_eval`.
- `smoke_test.py` - 2 items (1 vlm_query, 1 navigate), run first to catch integration bugs cheaply.
- `eval_pipeline.py` - runs all 13 items, writes `results/transcript.json` and every input/response WAV under `results/audio/`.
- `summarize.py` - aggregates into `results/summary.json` + `results/table_pipeline.tex`.
- `demo.py` - live single-turn demonstration (see below).

## Rerunning the evaluation

```
cd pipeline_eval
python -m venv venv                                              # first time only
venv\Scripts\python -m pip install requests pyyaml piper-tts faster-whisper
# Ollama must be running locally with qwen2.5:1.5b-instruct and moondream:latest pulled
# (both already present in this repo's Ollama instance - verified via `ollama list`)

venv\Scripts\python smoke_test.py                                # sanity-check first
venv\Scripts\python eval_pipeline.py
venv\Scripts\python summarize.py
```

## Running the live demo

```
cd pipeline_eval
venv\Scripts\python demo.py --text "What's on the kitchen table?" --image ..\vlm_eval\images\kitchen.jpg
venv\Scripts\python demo.py --text "take me to the bedroom"
venv\Scripts\python demo.py --text "stop" --simulate-voice     # shows the voice-input path with no microphone
venv\Scripts\python demo.py --voice path\to\recording.wav --image ..\vlm_eval\images\bedroom.jpg
```

## Web interface

A browser-based UI over the same pipeline (`pipeline_common.py`), for a
live, clickable demonstration instead of the CLI. Supports typed text
*and* real microphone recording (via the browser's MediaRecorder API - the
audio is decoded directly by `faster-whisper`/PyAV, no conversion step
needed).

```
cd pipeline_eval
venv\Scripts\python -m pip install fastapi "uvicorn[standard]" python-multipart   # first time only
venv\Scripts\python -m uvicorn webapp.server:app --host 127.0.0.1 --port 8000
```

Then open `http://localhost:8000` (use `localhost`, not a LAN IP, so the
browser treats mic access as a secure context). Pick a "camera frame"
stand-in image, type or record a command, and watch the router decision,
VLM answer (if any), and spoken + written response come back live.

Today this backend calls Ollama/Piper/faster-whisper directly in-process -
it is a stand-in for the real ROS2 nodes described in the Modern Tools list
of `ch3_design_implementation.tex`, which names `roslibjs` over a ROS2
web-bridge (`rosbridge_suite`) websocket for the companion tablet/
touchscreen interface. The frontend (`webapp/static/app.js`) funnels every
turn through one `sendTurn()` function specifically so that swap is a
small, isolated change later, not a rewrite.

Prints a numbered step trace (input -> STT if applicable -> router JSON ->
VLM answer if applicable -> final response text + WAV path) and plays the
response audio via the stdlib `winsound` module (pass `--no-play` to
suppress). Every run is saved under `results/demo/<timestamp>/` (input WAV
if applicable, `response.wav`, `trace.json`).

## Metrics (`results/table_pipeline.tex`)

- Mean input WER (TTS-fabricated spoken input -> STT round trip).
- Recognized-text routing accuracy (post-STT), graded with the imported `grade_item`.
- **Cascading routing-error rate** - not measured anywhere else in the thesis: the fraction of items where the router's output on STT-recognized text differs from its output on the original ground-truth text, i.e. how often an STT slip actually *changes the routing decision* rather than just showing up as WER in isolation.
- VLM answer accuracy + hallucination rate on the 8 `vlm_query` items, using the STT-recognized query text.
- Latency breakdown: mean STT, router, VLM (vlm_query subset only), response-TTS, and total end-to-end (input-TTS is excluded from "system" latency since it only exists to fabricate input, same distinction `speech_eval` draws for its own numbers).
- Response completeness: confirmation that every item produced both a non-empty response text and a valid response `.wav` - the direct, quantitative demonstration of "response comes as voice and text both."

## Honest limitations of this measurement

Same spirit as `router_eval/README.md` and `vlm_eval/README.md`:

1. TTS-fabricated "spoken" input stands in for real recordings - no real
   human voice recordings were available, same caveat as `speech_eval`.
2. Non-VLM response wording (`synthesize_response_text`) is a harness
   stand-in for demonstration purposes, not literal production TTS text -
   see the reuse note above.
3. 13-item set is a small, self-authored, representative subset chosen to
   demonstrate the full loop, not a statistically powered sample.
4. Single pass, no repeated trials.
5. Grading is fully automated (the same exact/safe_ood router grading and
   open/presence VLM grading already used elsewhere), no independent human
   review of this specific run.
6. `demo.py`'s audio playback can only be verified by actually running it on
   this machine - it cannot be demonstrated from within an automated eval
   run.

## Measured results (2026-07-13 run)

| Metric | Value |
|---|---|
| Mean input WER (TTS-in -> STT) | 3.8% |
| Recognized-text routing accuracy (4 exact-graded items) | 100.0% (4/4) |
| Cascading error rate, full JSON (incl. query wording) | 15.4% (2/13) |
| Cascading error rate, intent+destination only | **0.0% (0/13)** |
| VLM answer accuracy (post-STT, 8 vlm_query items) | 87.5% (7/8) |
| VLM hallucination rate | 50.0% (1/2 probes) |
| Mean STT latency | 0.760 s |
| Mean router latency | 2.904 s |
| Mean VLM latency (vlm_query only) | 2.731 s |
| Mean response-TTS latency | 0.344 s |
| Mean total end-to-end latency | 5.688 s |
| Response completeness (text + audio) | 100.0% (13/13) |

Both flagged "cascading" items (`#8`, `#12`) kept the *same* intent and
destination between the ground-truth-text and recognized-text routing
calls - only the free-text `query` field's paraphrase wording differed
(e.g. STT's "Are their chairs around the table?" vs. the original "Are
there chairs around the table?" still routed to the same
`intent=vlm_query`). So the practically meaningful number is the
intent+destination-only rate: **0/13**, i.e. in this small sample no STT
error actually changed a routing decision.

The one real, reportable failure: item `#2` ("Is there a television in
front of me?", against `kitchen.jpg`, a deliberate absent-object probe)
was hallucinated - Moondream answered "Yes, there is a TV in the kitchen
area." when no TV is present in the image. This is a genuine finding, not
swept under the rug: it's the only wrong answer and the only hallucination
in the 8-item VLM subset, and it reproduces the same class of hallucination
risk `vlm_eval`'s own larger (28-item) evaluation is designed to probe -
here on a much smaller sample, so a single miss moves the rate a lot
(1/2 = 50%). See Chapter 4 S4.2.4 for how this is reported.

Item `#13` ("take me to the garage") is also worth noting: consistent with
`router_eval`'s own finding, the router did not self-reject the
out-of-map destination (`intent=navigate`, `destination=garage`), but
`synthesize_response_text()`'s semantic-map validation check caught it and
produced a clarifying response instead of a bogus navigation confirmation -
a concrete, pipeline-level demonstration of why that validation layer is
architecturally non-negotiable (`ch3_design_implementation.tex` S3.4.3).

Item `#10` ("wheel me to the bedroom please") was transcribed with a
33% WER ("We'll meet to the bedroom please.") yet the router still
recovered the correct `intent=navigate, destination=bedroom` - a small,
concrete example of the router's robustness to STT noise even without a
routing-decision change being counted as a "success" anywhere else in this
table.

See `results/summary.json` / `results/table_pipeline.tex` for the full
machine-readable output, and Chapter 4
(`final_book/chapters/ch4_results_discussion.tex`, S4.2.4) for how these
numbers are reported in the thesis.
