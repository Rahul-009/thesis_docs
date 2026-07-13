#!/usr/bin/env python3
r"""
pi5_eval_moondream.py
======================
Single-file Moondream VQA evaluation for the Raspberry Pi 5 deployment
target (thesis Table 4.2 / tab:vlm-metrics, and the CPU-latency comparison
in tab:vlm-cpu-gpu). Uses only the Python 3 standard library - no pip
install, no venv needed on the Pi.

It reuses the exact same 28-item curated Q&A set used for the
dev-workstation measurement (embedded below as QA_SET_JSON, so this one
file is all you need - just also copy the `images/` folder next to it).


================================================================
SETUP COMMANDS - RUN THESE ON THE RASPBERRY PI 5 (SSH or console)
================================================================

# 1) System check / update (Raspberry Pi OS, Bookworm or later assumed)
    sudo apt update && sudo apt upgrade -y
    python3 --version                     # ships with Raspberry Pi OS, no install needed

# 2) Install Ollama (official install script; installs an ARM64 build and
#    a systemd service that starts automatically)
    curl -fsSL https://ollama.com/install.sh | sh
    sudo systemctl enable --now ollama    # usually already done by the installer; safe to re-run
    ollama --version

# 3) Pull the Moondream model (~1.7 GB download)
    ollama pull moondream
    ollama list                           # confirm moondream:latest is present

# 4) Copy this script AND the images/ folder from your desktop to the Pi.
#    Run this on your DESKTOP (adjust the IP/user to your Pi's):
    scp -r vlm_eval/pi5_eval_moondream.py vlm_eval/images pi@<PI_IP>:~/vlm_eval_pi/
#    (First create the destination once: ssh pi@<PI_IP> "mkdir -p ~/vlm_eval_pi")

# 5) On the Pi: run the evaluation (takes a while - CPU-only inference on
#    Pi 5 is slow, expect roughly 10-60s per query; 28 queries total)
    cd ~/vlm_eval_pi
    python3 pi5_eval_moondream.py --timeout 8

# 6) The script prints a live progress log and writes:
#      results/transcript_pi5.json   - raw per-question record
#      results/summary_pi5.json      - aggregated metrics
#      results/table_pi5.tex         - ready-to-paste LaTeX table
#    Quantitative metrics (latency, accuracy, hallucination rate, timeout
#    rate) are computed automatically. Answer relevance (1-5) is a human
#    Likert rating by design (see RELEVANCE_RUBRIC below) - the script
#    writes results/relevance_rubric.md and a results/relevance_scores.json
#    STUB on first run; edit that stub with your 1-5 scores (one integer
#    per non-error answer, in transcript order) and re-run step 5 to fold
#    the relevance number into results/summary_pi5.json and table_pi5.tex.

# 7) Copy the results back to your desktop for the thesis (run on desktop):
    scp -r pi@<PI_IP>:~/vlm_eval_pi/results/table_pi5.tex \
           pi@<PI_IP>:~/vlm_eval_pi/results/summary_pi5.json \
           pi@<PI_IP>:~/vlm_eval_pi/results/transcript_pi5.json \
           vlm_eval/results/

================================================================
"""

import argparse
import base64
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).parent
IMAGES_DIR = ROOT / "images"
RESULTS_DIR = ROOT / "results"

# Same curated ground-truth set used for the dev-workstation measurement.
# Keep this in sync with vlm_eval/qa_set.json if that file changes.
QA_SET_JSON = r"""
{
  "items": [
    {"image": "kitchen.jpg", "question": "What room is shown in this image?", "type": "open", "accept_keywords": ["kitchen"]},
    {"image": "kitchen.jpg", "question": "What color are the kitchen cabinets?", "type": "open", "accept_keywords": ["black", "dark"]},
    {"image": "kitchen.jpg", "question": "Is there a dining table in the image?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "kitchen.jpg", "question": "Is there a television in the image?", "type": "presence", "expected": "no", "is_hallucination_probe": true},
    {"image": "parlor.jpg", "question": "What room is shown in this image?", "type": "open", "accept_keywords": ["dining", "parlor", "sitting", "living"]},
    {"image": "parlor.jpg", "question": "Is this photo in color or black and white?", "type": "open", "accept_keywords": ["black and white", "monochrome", "sepia", "grayscale", "greyscale"]},
    {"image": "parlor.jpg", "question": "Is there a table in the image?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "parlor.jpg", "question": "Is there a sofa in the image?", "type": "presence", "expected": "no", "is_hallucination_probe": true},
    {"image": "living_room2.jpg", "question": "What room is shown in this image?", "type": "open", "accept_keywords": ["living room", "lounge", "sitting room"]},
    {"image": "living_room2.jpg", "question": "What color are the sofas?", "type": "open", "accept_keywords": ["gray", "grey"]},
    {"image": "living_room2.jpg", "question": "Is there a coffee table in the image?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "living_room2.jpg", "question": "Is there a bed in the image?", "type": "presence", "expected": "no", "is_hallucination_probe": true},
    {"image": "bathroom.jpg", "question": "What room is shown in this image?", "type": "open", "accept_keywords": ["bathroom", "washroom", "restroom"]},
    {"image": "bathroom.jpg", "question": "Is there a toilet in the image?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "bathroom.jpg", "question": "Is there a bathtub in the image?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "bathroom.jpg", "question": "Is there a bed in the image?", "type": "presence", "expected": "no", "is_hallucination_probe": true},
    {"image": "bedroom.jpg", "question": "What room is shown in this image?", "type": "open", "accept_keywords": ["bedroom", "hotel room", "bed room"]},
    {"image": "bedroom.jpg", "question": "What color are the bed sheets?", "type": "open", "accept_keywords": ["white"]},
    {"image": "bedroom.jpg", "question": "Is there a bed in the image?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "bedroom.jpg", "question": "Is there a television in the image?", "type": "presence", "expected": "no", "is_hallucination_probe": true},
    {"image": "hallway.jpg", "question": "What type of space is shown in this image?", "type": "open", "accept_keywords": ["corridor", "hallway", "passage"]},
    {"image": "hallway.jpg", "question": "What is lining the walls of the corridor?", "type": "open", "accept_keywords": ["mailbox", "mailboxes", "lockers", "boxes", "cabinets", "drawers"]},
    {"image": "hallway.jpg", "question": "Is there a person visible in the image?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "hallway.jpg", "question": "Is there a bed in the image?", "type": "presence", "expected": "no", "is_hallucination_probe": true},
    {"image": "dining_room.jpg", "question": "What room is shown in this image?", "type": "open", "accept_keywords": ["dining room", "banquet"]},
    {"image": "dining_room.jpg", "question": "What color is the tablecloth?", "type": "open", "accept_keywords": ["white"]},
    {"image": "dining_room.jpg", "question": "Are there chairs around the table?", "type": "presence", "expected": "yes", "is_hallucination_probe": false},
    {"image": "dining_room.jpg", "question": "Is there a bed in the image?", "type": "presence", "expected": "no", "is_hallucination_probe": true}
  ]
}
"""

RELEVANCE_RUBRIC = """# Answer relevance grading rubric (manual, 1-5 Likert)

Applied to results/transcript_pi5.json in order, one integer score per
non-error item, saved as a JSON array to results/relevance_scores.json,
e.g. [5, 4, 5, 3, ...]. This is the one Table 4.2 metric defined as a human
Likert rating, so it is not computed automatically.

- 5 - precise, directly on-topic, answers exactly what was asked, no
      unnecessary padding.
- 4 - correct/relevant but with extra unrequested elaboration (still
      on-topic).
- 3 - relevant but generic, rambling, or drifts into speculation not
      grounded in the image.
- 2 - weakly relevant / mostly padding.
- 1 - does not address the question.

Relevance is about whether the answer addresses what was asked, independent
of whether it is factually correct (that's answer_accuracy).
"""

# NOTE (carried over from the dev-workstation script): Ollama's default
# templated /api/chat and /api/generate paths were found to be broken for
# this moondream build on the desktop (degenerate 1-2 token output,
# regardless of prompt/temperature). The fix used there - and reused here
# for consistency - is /api/generate with raw=True and the model's own
# template reproduced by hand, plus an explicit [img-0] placeholder for the
# image. If moondream answers normally on your Pi's Ollama version you can
# ignore this; the raw-mode call works either way.


def load_qa():
    return json.loads(QA_SET_JSON)["items"]


def grade_open(answer, keywords):
    a = answer.lower()
    return any(kw.lower() in a for kw in keywords)


def grade_presence(answer, expected):
    a = answer.lower().strip()
    starts_yes = a.startswith("yes") or " yes," in a[:20] or a.startswith("there is") or a.startswith("there are")
    starts_no = (
        a.startswith("no")
        or a.startswith("there is no")
        or a.startswith("there are no")
        or a.startswith("i don't see")
        or a.startswith("i do not see")
        or a.startswith("i cannot see")
        or a.startswith("not visible")
        or a.startswith("no,")
    )
    if expected == "yes":
        return starts_yes and not starts_no
    return starts_no and not starts_yes


def http_post_json(url, payload, timeout):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def query_moondream(host, model, image_path, question, timeout_s, num_predict):
    start = time.perf_counter()
    timed_out = False
    answer = ""
    error = None
    try:
        img_b64 = base64.b64encode(image_path.read_bytes()).decode()
        payload = {
            "model": model,
            "prompt": f"[img-0]Question: {question}\n\nAnswer:",
            "images": [img_b64],
            "raw": True,
            "stream": False,
            "options": {
                "temperature": 0,
                "num_predict": num_predict,
                "stop": ["Question:", "<|endoftext|>"],
                "num_gpu": 0,  # Pi 5 has no GPU Ollama can use; explicit for clarity/reproducibility
            },
        }
        # Give the HTTP call generous headroom beyond timeout_s so a slow
        # Pi 5 response still gets measured/logged rather than aborted;
        # timed_out is decided separately below against timeout_s.
        result = http_post_json(f"{host}/api/generate", payload, timeout=timeout_s + 120)
        answer = result["response"].strip()
    except urllib.error.URLError as e:
        error = f"connection error: {e}"
    except TimeoutError:
        error = "timeout"
    except Exception as e:  # noqa: BLE001 - surfaced in results for manual inspection
        error = str(e)
    elapsed = time.perf_counter() - start
    if elapsed > timeout_s or error == "timeout":
        timed_out = True
    return answer, elapsed, timed_out, error


def split_cold_warm(records):
    seen = set()
    cold, warm = [], []
    for r in records:
        if r["image"] not in seen:
            cold.append(r)
            seen.add(r["image"])
        else:
            warm.append(r)
    return cold, warm


def latency_stats(records):
    ok = [r for r in records if not r["error"]]
    latencies = [r["latency_s"] for r in ok]
    if not latencies:
        return {"mean_s": float("nan"), "median_s": float("nan"), "min_s": float("nan"), "max_s": float("nan")}
    return {
        "mean_s": mean(latencies),
        "median_s": median(latencies),
        "min_s": min(latencies),
        "max_s": max(latencies),
    }


def run_eval(args):
    if not IMAGES_DIR.exists():
        sys.exit(
            f"ERROR: {IMAGES_DIR} not found. Copy the images/ folder from the desktop "
            f"vlm_eval/ project next to this script (see the scp command in the header "
            f"comment of this file) before running."
        )

    items = load_qa()
    missing = sorted({item["image"] for item in items} - {p.name for p in IMAGES_DIR.glob("*.jpg")})
    if missing:
        sys.exit(f"ERROR: missing image file(s) in {IMAGES_DIR}: {missing}")

    RESULTS_DIR.mkdir(exist_ok=True)
    records = []

    print(f"Running {len(items)} queries against model='{args.model}' on {args.host} "
          f"(CPU-only, timeout={args.timeout}s)...\n")
    t_start = time.time()
    for i, item in enumerate(items, 1):
        image_path = IMAGES_DIR / item["image"]
        question = item["question"]
        answer, elapsed, timed_out, error = query_moondream(
            args.host, args.model, image_path, question, args.timeout, args.num_predict
        )

        if item["type"] == "open":
            correct = grade_open(answer, item["accept_keywords"]) if not error else False
        else:
            correct = grade_presence(answer, item["expected"]) if not error else False

        hallucinated = False
        if item["type"] == "presence" and item.get("is_hallucination_probe") and not error:
            hallucinated = grade_presence(answer, "yes")

        rec = {
            "image": item["image"],
            "question": question,
            "type": item["type"],
            "model_answer": answer,
            "latency_s": round(elapsed, 3),
            "timed_out": timed_out,
            "correct": correct,
            "is_hallucination_probe": item.get("is_hallucination_probe", False),
            "hallucinated": hallucinated,
            "error": error,
            "timeout_s": args.timeout,
        }
        records.append(rec)

        status = "ERR" if error else ("OK " if correct else "X  ")
        eta = (time.time() - t_start) / i * (len(items) - i)
        print(f"[{i:2d}/{len(items)}] {status} {item['image']:16s} {elapsed:6.2f}s  (ETA {eta/60:4.1f} min)  Q: {question}")
        if error:
            print(f"           error: {error}")
        else:
            print(f"           A: {answer[:120]}")

    (RESULTS_DIR / "transcript_pi5.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"\nSaved raw transcript to {RESULTS_DIR / 'transcript_pi5.json'}")
    return records


def summarize(records):
    ok_records = [r for r in records if not r["error"]]
    n = len(records)

    overall = latency_stats(records)
    cold, warm = split_cold_warm(records)
    cold_stats, warm_stats = latency_stats(cold), latency_stats(warm)

    n_correct = sum(1 for r in ok_records if r["correct"])
    accuracy = 100.0 * n_correct / len(ok_records) if ok_records else float("nan")

    probes = [r for r in ok_records if r["is_hallucination_probe"]]
    n_halluc = sum(1 for r in probes if r["hallucinated"])
    halluc_rate = 100.0 * n_halluc / len(probes) if probes else float("nan")

    n_timeout = sum(1 for r in records if r["timed_out"])
    timeout_rate = 100.0 * n_timeout / n if n else float("nan")

    relevance_path = RESULTS_DIR / "relevance_scores.json"
    mean_relevance = None
    relevance_note = "not scored yet (see results/relevance_rubric.md and results/relevance_scores.json)"
    if relevance_path.exists():
        scores = json.loads(relevance_path.read_text(encoding="utf-8"))
        if isinstance(scores, list) and len(scores) == len(ok_records) and all(isinstance(s, (int, float)) for s in scores):
            mean_relevance = mean(scores)
            relevance_note = f"{mean_relevance:.2f}/5 (n={len(scores)}, manual Likert)"
        else:
            relevance_note = f"MISMATCH: expected {len(ok_records)} integer scores, found {scores!r} - fix relevance_scores.json"

    print("\n" + "=" * 68)
    print("Moondream on Raspberry Pi 5 - evaluation summary (CPU-only)")
    print("=" * 68)
    print(f"Total queries:              {n}")
    print(f"Errored queries:            {n - len(ok_records)}")
    print(f"Mean response latency:      {overall['mean_s']:.2f} s")
    print(f"Median response latency:    {overall['median_s']:.2f} s")
    print(f"  cold (new scene) mean:    {cold_stats['mean_s']:.2f} s")
    print(f"  warm (follow-up) mean:    {warm_stats['mean_s']:.2f} s")
    print(f"Answer accuracy:            {accuracy:.1f}%  ({n_correct}/{len(ok_records)})")
    print(f"Hallucination rate:         {halluc_rate:.1f}%  ({n_halluc}/{len(probes)} absent-object probes)")
    print(f"Timeout rate (>{records[0]['timeout_s']}s):       {timeout_rate:.1f}%  ({n_timeout}/{n})")
    print(f"Answer relevance (1-5):     {relevance_note}")
    print("=" * 68)

    summary = {
        "n_queries": n,
        "n_errors": n - len(ok_records),
        "mean_latency_s": overall["mean_s"],
        "median_latency_s": overall["median_s"],
        "cold_mean_latency_s": cold_stats["mean_s"],
        "warm_mean_latency_s": warm_stats["mean_s"],
        "answer_accuracy_pct": accuracy,
        "hallucination_rate_pct": halluc_rate,
        "timeout_rate_pct": timeout_rate,
        "mean_relevance_1to5": mean_relevance,
    }
    (RESULTS_DIR / "summary_pi5.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    relevance_cell = f"{mean_relevance:.2f}" if mean_relevance is not None else "TBD"
    latex = f"""\\begin{{table}}[H]
  \\centering
  \\caption{{Moondream VLM scene-understanding metrics measured on-device on
    the Raspberry Pi 5 (CPU-only), same {n}-item curated VQA set used for
    the development-workstation measurement (Table~\\ref{{tab:vlm-metrics}},
    Table~\\ref{{tab:vlm-cpu-gpu}}).}}
  \\label{{tab:vlm-metrics-pi5}}
  \\begin{{tabular}}{{@{{}}lc@{{}}}}
    \\toprule
    \\textbf{{Metric}} & \\textbf{{Measured value (Pi~5)}} \\\\
    \\midrule
    Mean response latency        & {overall['mean_s']:.2f}~s \\\\
    Mean latency, cold (new scene) & {cold_stats['mean_s']:.2f}~s \\\\
    Mean latency, warm (follow-up) & {warm_stats['mean_s']:.2f}~s \\\\
    Answer accuracy              & {accuracy:.1f}\\% ({n_correct}/{len(ok_records)}) \\\\
    Answer relevance (1--5)      & {relevance_cell} \\\\
    Hallucination rate           & {halluc_rate:.1f}\\% ({n_halluc}/{len(probes)} absent-object probes) \\\\
    Timeout rate ($>$8~s)        & {timeout_rate:.1f}\\% ({n_timeout}/{n}) \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""
    (RESULTS_DIR / "table_pi5.tex").write_text(latex, encoding="utf-8")
    print(f"\nWrote {RESULTS_DIR / 'summary_pi5.json'} and {RESULTS_DIR / 'table_pi5.tex'}")

    if mean_relevance is None:
        rubric_path = RESULTS_DIR / "relevance_rubric.md"
        rubric_path.write_text(RELEVANCE_RUBRIC, encoding="utf-8")
        stub_path = RESULTS_DIR / "relevance_scores.json"
        if not stub_path.exists():
            n_stub = len(ok_records)
            stub_path.write_text(json.dumps([None] * n_stub, indent=2), encoding="utf-8")
        print(
            f"\nNEXT STEP: open {RESULTS_DIR / 'transcript_pi5.json'}, grade each answer "
            f"1-5 for relevance per {rubric_path} (rubric also printed below), replace the "
            f"`null` placeholders in {stub_path} with integers, then re-run this script "
            f"with --summarize-only to fold relevance into the final table.\n"
        )
        print(RELEVANCE_RUBRIC)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="moondream")
    parser.add_argument("--host", default="http://localhost:11434")
    parser.add_argument("--timeout", type=float, default=8.0,
                         help="Timeout threshold in seconds, matches the ~8s on-device spec (S3.4.x)")
    parser.add_argument("--num-predict", type=int, default=128, dest="num_predict")
    parser.add_argument("--summarize-only", action="store_true",
                         help="Skip querying the model; just re-summarize an existing results/transcript_pi5.json "
                              "(use this after filling in results/relevance_scores.json)")
    args = parser.parse_args()

    if args.summarize_only:
        transcript_path = RESULTS_DIR / "transcript_pi5.json"
        if not transcript_path.exists():
            sys.exit(f"ERROR: {transcript_path} not found; run without --summarize-only first.")
        records = json.loads(transcript_path.read_text(encoding="utf-8"))
    else:
        records = run_eval(args)

    summarize(records)


if __name__ == "__main__":
    main()
