"""
Run the 13-item curated test_set.json through the full pipeline
(TTS(fabricated spoken input)->STT->router->[VLM if intent=vlm_query]->
response text->TTS) and write results/transcript.json.

Usage:
    venv\\Scripts\\python eval_pipeline.py [--router-model qwen2.5:1.5b-instruct]
        [--vlm-model moondream] [--host http://localhost:11434]
"""

import argparse
import json
from pathlib import Path

from pipeline_common import (
    DEFAULT_HOST,
    DEFAULT_ROUTER_MODEL,
    DEFAULT_VLM_MODEL,
    run_pipeline_item,
)

ROOT = Path(__file__).parent
TEST_SET_PATH = ROOT / "test_set.json"
RESULTS_DIR = ROOT / "results"


def load_test_set():
    return json.loads(TEST_SET_PATH.read_text(encoding="utf-8"))["items"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--router-model", default=DEFAULT_ROUTER_MODEL)
    parser.add_argument("--vlm-model", default=DEFAULT_VLM_MODEL)
    parser.add_argument("--host", default=DEFAULT_HOST)
    args = parser.parse_args()

    RESULTS_DIR.mkdir(exist_ok=True)
    items = load_test_set()
    records = []

    print(f"Running {len(items)} items through the full pipeline "
          f"(router={args.router_model}, vlm={args.vlm_model}) on {args.host}...\n")
    for i, item in enumerate(items, 1):
        rec = run_pipeline_item(
            item, host=args.host, router_model=args.router_model,
            vlm_model=args.vlm_model,
        )
        records.append(rec)

        status = "ERR" if (rec["router_error"] or rec["vlm_error"]) else "OK "
        print(f"[{i:2d}/{len(items)}] {status} {item['category']:20s} "
              f"total={rec['total_latency_s']:5.2f}s  U: {item['utterance']}")
        print(f"           recognized: {rec['recognized_text']!r} (WER={rec['input_wer']:.2f})")
        print(f"           -> intent={rec['parsed_intent']!r} destination={rec['parsed_destination']!r}"
              f" query={rec['parsed_query']!r}")
        if rec["vlm_answer"] is not None:
            print(f"           VLM answer: {rec['vlm_answer'][:100]!r}")
        print(f"           response: {rec['response_text']!r}")

    out_path = RESULTS_DIR / "transcript.json"
    out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"\nSaved raw transcript to {out_path}")
    print("Next: run summarize.py for the pipeline metrics table.")


if __name__ == "__main__":
    main()
