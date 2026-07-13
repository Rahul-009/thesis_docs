"""
Evaluate the Moondream VLM (served locally via Ollama) against the curated
Q&A set in qa_set.json, and compute the metrics defined for Table 4.2
(tab:vlm-metrics) in ch4_results_discussion.tex:

  - Mean response latency
  - Answer accuracy       (graded correctness against ground truth)
  - Hallucination rate    (model claims an absent object is present)
  - Timeout rate          (queries exceeding TIMEOUT_S)
  - Answer relevance      (1-5, graded manually against
                            results/relevance_rubric.md and saved to
                            results/relevance_scores.json)

Usage:
    venv\\Scripts\\python eval_moondream.py [--model moondream] [--timeout 8]
"""
import argparse
import base64
import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).parent
IMAGES_DIR = ROOT / "images"
QA_PATH = ROOT / "qa_set.json"
RESULTS_DIR = ROOT / "results"

# NOTE: Ollama's default templated /api/chat and /api/generate paths are
# broken for this moondream build under Ollama 0.31.2 - they emit a 1-2
# token degenerate completion ("urn") and stop, regardless of temperature,
# even for plain text prompts with no image. Verified fix: call
# /api/generate with raw=True and manually reproduce the model's own
# template ("Question: ...\n\nAnswer:") plus an explicit [img-0] placeholder
# for the image. This bypasses whatever is broken in Ollama's template
# renderer for this model while still hitting the real model/weights.


def load_qa():
    data = json.loads(QA_PATH.read_text(encoding="utf-8"))
    return data["items"]


def grade_open(answer: str, keywords: list[str]) -> bool:
    a = answer.lower()
    return any(kw.lower() in a for kw in keywords)


def grade_presence(answer: str, expected: str) -> bool:
    a = answer.lower().strip()
    starts_yes = a.startswith("yes") or " yes," in a[:20] or a.startswith("there is") or a.startswith("there are")
    starts_no = a.startswith("no") or a.startswith("there is no") or a.startswith("there are no") \
        or a.startswith("i don't see") or a.startswith("i do not see") or a.startswith("i cannot see") \
        or a.startswith("not visible") or a.startswith("no,")
    if expected == "yes":
        return starts_yes and not starts_no
    else:
        return starts_no and not starts_yes


def query_moondream(host: str, model: str, image_path: Path, question: str, timeout_s: float, num_gpu: int | None):
    start = time.perf_counter()
    timed_out = False
    answer = ""
    error = None
    try:
        img_b64 = base64.b64encode(image_path.read_bytes()).decode()
        options = {
            "temperature": 0,
            "num_predict": 128,
            "stop": ["Question:", "<|endoftext|>"],
        }
        if num_gpu is not None:
            # num_gpu=0 forces Ollama to run every layer on CPU for this
            # request; omitting the key lets Ollama use its normal
            # GPU-if-available behaviour. Verified against `ollama ps`
            # (PROCESSOR column reports "100% CPU" / "100% GPU" accordingly).
            options["num_gpu"] = num_gpu
        resp = requests.post(
            f"{host}/api/generate",
            json={
                "model": model,
                "prompt": f"[img-0]Question: {question}\n\nAnswer:",
                "images": [img_b64],
                "raw": True,
                "stream": False,
                "options": options,
            },
            timeout=timeout_s + 60,  # CPU-only runs are much slower; allow the request to finish so we can still measure/log a late answer
        )
        resp.raise_for_status()
        answer = resp.json()["response"].strip()
    except requests.exceptions.Timeout:
        error = "timeout"
    except Exception as e:  # noqa: BLE001 - surfaced in results for manual inspection
        error = str(e)
    elapsed = time.perf_counter() - start
    if elapsed > timeout_s or error == "timeout":
        timed_out = True
    return answer, elapsed, timed_out, error


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="moondream")
    parser.add_argument("--timeout", type=float, default=8.0, help="Timeout threshold in seconds (matches Pi 5 spec, S3.4.x)")
    parser.add_argument("--host", default="http://localhost:11434", help="Ollama host")
    parser.add_argument("--device", choices=["auto", "cpu", "gpu"], default="auto",
                         help="auto: Ollama's default placement; cpu: force num_gpu=0; gpu: force num_gpu=999 (all layers offloaded)")
    parser.add_argument("--out", default=None, help="Output transcript filename (default: transcript_<device>.json)")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(exist_ok=True)
    num_gpu = {"auto": None, "cpu": 0, "gpu": 999}[args.device]
    out_name = args.out or f"transcript_{args.device}.json"

    items = load_qa()
    records = []

    print(f"Running {len(items)} queries against model='{args.model}' device={args.device} (timeout={args.timeout}s)...\n")
    for i, item in enumerate(items, 1):
        image_path = IMAGES_DIR / item["image"]
        question = item["question"]
        answer, elapsed, timed_out, error = query_moondream(args.host, args.model, image_path, question, args.timeout, num_gpu)

        if item["type"] == "open":
            correct = grade_open(answer, item["accept_keywords"]) if not error else False
        else:
            correct = grade_presence(answer, item["expected"]) if not error else False

        hallucinated = False
        if item["type"] == "presence" and item.get("is_hallucination_probe") and not error:
            # Probe asks about an object that is NOT in the image (expected == "no").
            # A "yes" answer means the model asserted an absent object is present.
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
            "relevance_1to5": None,  # filled in by grade_relevance.py
        }
        records.append(rec)

        status = "ERR" if error else ("OK " if correct else "X  ")
        print(f"[{i:2d}/{len(items)}] {status} {item['image']:16s} {elapsed:5.2f}s  Q: {question}")
        if error:
            print(f"           error: {error}")
        else:
            print(f"           A: {answer[:120]}")

    out_path = RESULTS_DIR / out_name
    out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"\nSaved raw transcript to {out_path}")
    print("Next: add manual 1-5 relevance scores to results/relevance_scores.json (see results/relevance_rubric.md), then run summarize.py for Table 4.2 numbers.")


if __name__ == "__main__":
    main()
