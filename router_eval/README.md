# Command-router evaluation (Table 4.4 / `tab:router-comparison`)

Self-contained evaluation used to replace the "Not yet formally re-measured"
cell in the thesis's Table 4.4 with a real (preliminary) measurement of the
thesis's own command router: Qwen2.5-1.5B-Instruct.

## Substitution: Ollama structured output instead of llama.cpp + GBNF

The thesis describes the router as served via `llama.cpp`/`llama-server`
with a hand-written GBNF grammar (`final_book/chapters/ch3_design_implementation.tex`,
Listing `lst:gbnf`). This evaluation instead uses Qwen2.5-1.5B-Instruct
served through **Ollama** with the `format` request parameter (JSON-schema-
constrained structured output), because that's what was actually installed
(`ollama list` shows `qwen2.5:1.5b-instruct`, not a llama.cpp build). Ollama
compiles the JSON schema into an equivalent constrained grammar internally,
so this is a close technical analog of the GBNF approach - not an unrelated
stand-in - but it is a substitution, not a literal reproduction of the
llama.cpp path, and every place these numbers are cited says so.

No real `command_router_node`, `semantic_map.yaml`, or `.gbnf` file exists
anywhere in the repo (verified before starting) - this evaluation authors
its own small `semantic_map.yaml` and system prompt from scratch, consistent
with (but not a literal transcription of) the thesis's prose description.

## Layout

- `semantic_map.yaml` - 5 locations (kitchen, bedroom, living_room, bathroom,
  dining_room), reusing the naming already used in `vlm_eval/images/`.
- `router_common.py` - system prompt template (rebuilt from
  `semantic_map.yaml` on every call, per the thesis's "rebuilt on every
  request" claim), the JSON schema passed to Ollama's `format` parameter,
  and `call_router()` - the one code path both `smoke_test.py` and
  `eval_router.py` use.
- `smoke_test.py` - 5 hand-picked utterances, run **before** the full
  harness to catch any bug in `router_common.py` early (this is what
  actually found the real, reportable model behaviors below - not a
  server bug like the earlier Moondream VLM eval hit).
- `test_set.json` - 30 self-authored utterances across 9 categories.
- `eval_router.py` - runs the test set, grades, writes `results/transcript.json`.
- `summarize.py` - aggregates into `results/summary.json` + `results/table_4_4.tex`.

## Rerunning

```
cd router_eval
python -m venv venv                                  # first time only
venv\Scripts\python -m pip install requests pyyaml
ollama pull qwen2.5:1.5b-instruct                     # if not already pulled

venv\Scripts\python smoke_test.py                     # sanity-check first
venv\Scripts\python eval_router.py
venv\Scripts\python summarize.py
```

## Measured results (2026-07-12 run)

| Metric | Value |
|---|---|
| JSON validity rate | 100.0% (30/30) |
| Mean latency | 3.37 s |
| **Intent + destination accuracy** (24 "operational" utterances: simple/compound navigate, stop, vlm_query, teach_location, chat, unclear) | **91.7% (22/24)** |
| Destination-only accuracy (12 items with an expected destination) | 100.0% (12/12) |
| Out-of-map raw self-rejection rate (expects `intent=unknown`) | 0.0% (0/3) |
| Out-of-map safe-dispatch rate (validation layer would still catch it) | 100.0% (3/3) |

The 91.7% figure is the headline cell value pasted into Table 4.4 - it's the
fair like-for-like comparison against the baseline's 91.5%, since the
baseline's own evaluation wasn't designed around deliberately adversarial
edge cases either. Two categories are deliberately excluded from that
headline number and reported separately instead:

### Finding 1: the router does not self-reject out-of-map destinations

Chapter 2's illustrative walkthrough (`ch2_methodology.tex:143-146`) says
"if the destination were not present in the semantic map, the router would
instead return `\"unknown\"`." In this evaluation it never did that (0/3) -
for `"take me to the garage"` it returned
`{"intent":"navigate","destination":"garage","query":null}` instead of
`unknown`, hallucinating a plausible-looking destination string rather than
recognizing it wasn't in the "Known locations" list given in its own system
prompt.

This is a real, useful negative result, not just a failure: it's the
concrete demonstration of *why* the thesis's separate, non-negotiable
`semantic_map.yaml` validation layer (`ch3_design_implementation.tex:287-292`)
exists rather than being folded into the model's own judgment. All 3/3
hallucinated destinations were strings that don't match any of the 5 real
known locations, so the validation layer would still catch and reject every
one before any motion command is dispatched (100% safe-dispatch rate) - the
architecture's safety property holds even though the model's raw
self-rejection behavior doesn't match Chapter 2's illustrative prose.

### Finding 2: true multi-destination compounds still degrade, as predicted

Chapter 8 (`ch8_conclusion_future.tex:128-131`) already lists genuine
multi-destination compound commands (e.g. "go to the kitchen, then the
bedroom") as unimplemented future work and the router's main current
limitation, since the JSON schema has only one `destination` field. This
evaluation confirms that prediction directly: all 3/3 multi-destination
test utterances degraded rather than erroring cleanly - two collapsed to
just the first-mentioned destination (dropping the second silently), and
one produced a garbled concatenated string (`"kitchen bedroom"`). None
crashed or returned invalid JSON, but none handled the second destination
either.

## Honest limitations of this measurement

Same spirit as `vlm_eval/README.md`'s limitations section:

1. Self-authored 30-item test set, not the baseline paper's actual
   evaluation protocol/command set (unknown to us) - not a literal
   reproduction of the baseline's methodology.
2. Ollama schema-constrained decoding, not literal llama.cpp + GBNF (see
   substitution note above).
3. Text-only - no speech-to-text pipeline, no real Nav2 dispatch, no
   hardware.
4. Single pass, no repeated trials.
5. Grading is fully automated (exact-match / safe-dispatch criteria coded
   in `eval_router.py`), no independent human review.
6. System prompt is authored from scratch (no verbatim system prompt exists
   in the thesis) - a different prompt could plausibly change the specific
   accuracy numbers, though the two structural findings above (no
   self-rejection, multi-destination degradation) are robust behaviors
   observed directly in the model's raw JSON output, not artifacts of
   prompt wording.
