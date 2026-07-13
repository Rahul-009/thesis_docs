# Moondream VLM evaluation (Table 4.2 / `tab:vlm-metrics`)

Self-contained evaluation used to replace the illustrative placeholder values
in the thesis's Table 4.2 with a real (preliminary) measurement of the
Moondream VLM served locally via Ollama.

For the actual Raspberry Pi 5 deployment target, use `pi5_eval_moondream.py`
instead - it's a single self-contained file (stdlib only, no pip/venv
needed) with full setup + run instructions in its header comment. See
"Running on the Raspberry Pi 5" below.

## Layout

- `images/` - 7 CC-licensed indoor scene photos (kitchen, 2x living room,
  bathroom, bedroom, hallway, dining room), standing in for the case-study
  home until real on-site photos are captured. Sources in `images/SOURCES.md`.
- `qa_set.json` - 28 curated ground-truth Q&A items over those images (21
  open questions + 7 yes/no "absent-object" hallucination probes).
- `venv/` - isolated Python environment (not committed; recreate with the
  command below). Keeps `requests`/`pillow` off the system interpreter.
- `eval_moondream.py` - runs every question through the served model and
  writes `results/transcript_<device>.json` (`--device auto|cpu|gpu`).
- `summarize.py` - aggregates `results/transcript.json` (+ manual relevance
  scores) into the five Table 4.2 metrics and emits `results/table_4_2.tex`.
- `compare_devices.py` - diffs `results/transcript_gpu.json` vs
  `results/transcript_cpu.json` (latency, timeout rate, cold-vs-warm split,
  answer-content parity) and emits `results/table_cpu_vs_gpu.tex`.
- `results/` - `transcript.json` (canonical run backing Table 4.2, currently
  a copy of the GPU run), `transcript_gpu.json`/`transcript_cpu.json`
  (device-forced runs), `relevance_scores.json` + `relevance_rubric.md`
  (manual 1-5 relevance grading), `summary.json`, `device_comparison.json`,
  `table_4_2.tex` and `table_cpu_vs_gpu.tex` (ready to paste into the
  thesis).

## Rerunning

```
cd vlm_eval
python -m venv venv                       # first time only
venv\Scripts\python -m pip install requests pillow tqdm
ollama pull moondream                     # if not already pulled

# Table 4.2 (GPU-offloaded, matches the number cited in the thesis)
venv\Scripts\python eval_moondream.py --model moondream --timeout 8 --device gpu
copy results\transcript_gpu.json results\transcript.json
# read results/transcript.json, score relevance 1-5 per item into
# results/relevance_scores.json using the rubric in results/relevance_rubric.md
venv\Scripts\python summarize.py

# CPU vs GPU comparison (Table tab:vlm-cpu-gpu) - the CPU pass is much
# slower (~10-25s/query vs ~2.5-3s/query on GPU); expect several minutes.
venv\Scripts\python eval_moondream.py --model moondream --timeout 8 --device cpu
venv\Scripts\python compare_devices.py
```

`--device` maps to Ollama's per-request `num_gpu` option: `gpu` forces
`num_gpu=999` (every layer offloaded), `cpu` forces `num_gpu=0`, `auto`
(default) leaves Ollama's normal placement heuristic in charge. Confirm
actual placement with `ollama ps` (`PROCESSOR` column reports `100% GPU` /
`100% CPU`).

## Known Ollama bug (read before debugging "empty"/"urn" answers)

On this machine, Ollama 0.31.2's default `/api/chat` and templated
`/api/generate` paths are broken for the `moondream:latest` build: they
return a 1-2 token degenerate completion (literally `"urn"`) and stop, even
for plain text prompts with no image attached. Re-pulling the model does not
fix it. The verified workaround (already implemented in
`eval_moondream.py`) is to call `/api/generate` with `raw: true` and
manually reproduce the model's own template:

```
prompt = "[img-0]Question: <question>\n\nAnswer:"
images = [<base64 image>]
raw = true
```

`[img-0]` is Ollama's raw-mode placeholder telling it where to splice in
`images[0]`; omitting it causes a "Failed to tokenize prompt" 400 error.

## Honest limitations of this measurement

This is a **preliminary** measurement, not the full structured evaluation
the thesis calls for (see `sec:future-near-term` in Chapter 8):

1. Images are representative stand-ins, not photos of the actual case-study
   home.
2. Single pass over a 28-item set - no repeated trials, no statistical power
   analysis.
3. Answer accuracy/hallucination are graded automatically by keyword
   matching; answer relevance is graded by the thesis author against a
   written rubric, not by an independent panel of users.
4. Latency (both GPU and CPU-only) was measured on the development
   workstation (Intel Core i9-12900H / RTX 3060), not the Raspberry Pi 5
   deployment target, which has no GPU and a slower, architecturally
   different (Arm) CPU. The CPU-only numbers here are a more representative
   proxy for on-device behaviour than the GPU numbers, but still an
   optimistic lower bound, not a Pi 5 prediction.

Swap in real case-study photographs and ground truth (keep the same
`qa_set.json` schema) and rerun to get the case-study-grounded numbers.

## Running on the Raspberry Pi 5

`pi5_eval_moondream.py` is a standalone single-file version of this same
evaluation (embeds the 28-item Q&A set, uses only `urllib`/`json`/stdlib -
no `pip install`, no venv) meant to be copied onto the Pi 5 and run there
directly, to get real on-device CPU-only numbers instead of the
dev-workstation proxy above. Full setup + run commands are in the file's
top-of-file docstring; short version:

```
# On the Pi 5:
curl -fsSL https://ollama.com/install.sh | sh
ollama pull moondream

# On the desktop, copy the script + images over:
scp -r vlm_eval/pi5_eval_moondream.py vlm_eval/images pi@<PI_IP>:~/vlm_eval_pi/

# On the Pi 5:
cd ~/vlm_eval_pi && python3 pi5_eval_moondream.py --timeout 8
# grade relevance manually per results/relevance_rubric.md, fill in
# results/relevance_scores.json, then:
python3 pi5_eval_moondream.py --summarize-only
```

Produces `results/transcript_pi5.json`, `results/summary_pi5.json`, and
`results/table_pi5.tex` (labelled `tab:vlm-metrics-pi5`) - copy
`table_pi5.tex` back into the thesis alongside `tab:vlm-metrics` and
`tab:vlm-cpu-gpu` once you have it. Expect Pi 5 CPU-only latency to be
noticeably higher than the i9-12900H CPU numbers in `tab:vlm-cpu-gpu`
(different, weaker Arm CPU), especially on "cold" (first query per new
scene) queries - the same cold/warm split found on the desktop is computed
here too.

### Measured results (real Pi 5 run, folded into `tab:vlm-metrics-pi5`)

| Metric | GPU (RTX 3060) | CPU (i9-12900H) | **Pi 5 (CPU-only)** |
|---|---|---|---|
| Mean latency | 2.95 s | 5.12 s | **7.32 s** |
| Cold (new scene) mean | 3.99 s | 11.89 s | **21.11 s** |
| Warm (follow-up) mean | 2.61 s | 2.87 s | **2.72 s** |
| Timeout rate (>8s) | 0.0% | 25.0% | **25.0%** |
| Answer accuracy | 92.9% | 92.9% | **92.9% (26/28)** |
| Hallucination rate | - | - | **0.0% (0/7)** |
| Answer relevance (1-5) | 4.61 | - | **4.57** |

Accuracy, hallucination rate, and relevance are essentially unchanged across
all three hardware configurations - device placement affects only speed.
The Pi 5's cold-query latency (21.11 s) is ~1.8x the workstation CPU's
(11.89 s), consistent with its weaker Arm CPU, but warm-query latency
(2.72 s) is comparable to the workstation CPU (2.87 s) - the once-per-scene
image-encoding cost, not per-token decoding, is where the weaker CPU is
actually paid. All 7 timeouts were cold queries; no warm query timed out,
on any of the three hardware configurations tested.
