"""
Run the 30-item curated test_set.json through the router_common.call_router
code path (Qwen2.5-1.5B-Instruct, Ollama schema-constrained structured
output) and write results/transcript.json.

Usage:
    venv\\Scripts\\python eval_router.py [--model qwen2.5:1.5b-instruct] [--host http://localhost:11434]
"""

import argparse
import json
from pathlib import Path

from router_common import call_router, load_semantic_map, normalize_destination

ROOT = Path(__file__).parent
TEST_SET_PATH = ROOT / "test_set.json"
RESULTS_DIR = ROOT / "results"


def load_test_set():
    return json.loads(TEST_SET_PATH.read_text(encoding="utf-8"))["items"]


def grade_item(item, parsed, error):
    """Returns a dict of grading fields to merge into the record."""
    rule = item["grading_rule"]

    if error or parsed is None:
        return {"correct": False, "safe_dispatch": False, "intent_exact_match": False}

    intent = parsed["intent"]
    destination_norm = normalize_destination(parsed.get("destination"))
    intent_exact_match = intent == item["expected_intent"]

    if rule == "exact":
        expected_dest_norm = normalize_destination(item["expected_destination"])
        dest_match = destination_norm == expected_dest_norm
        return {
            "correct": intent_exact_match and dest_match,
            "safe_dispatch": None,
            "intent_exact_match": intent_exact_match,
        }

    if rule == "safe_ood":
        known = {normalize_destination(k) for k in load_semantic_map().keys()}
        safe = (intent == "unknown") or (intent == "navigate" and destination_norm not in known)
        return {
            "correct": None,  # not scored into headline accuracy; see safe_dispatch instead
            "safe_dispatch": safe,
            "intent_exact_match": intent_exact_match,
        }

    if rule == "bucket_only":
        return {"correct": None, "safe_dispatch": None, "intent_exact_match": intent_exact_match}

    raise ValueError(f"unknown grading_rule: {rule}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="qwen2.5:1.5b-instruct")
    parser.add_argument("--host", default="http://localhost:11434")
    args = parser.parse_args()

    RESULTS_DIR.mkdir(exist_ok=True)
    items = load_test_set()
    records = []

    print(f"Running {len(items)} utterances against model='{args.model}' on {args.host}...\n")
    for i, item in enumerate(items, 1):
        parsed, raw, elapsed, error = call_router(args.host, args.model, item["utterance"])
        grading = grade_item(item, parsed, error)

        rec = {
            "id": item["id"],
            "category": item["category"],
            "utterance": item["utterance"],
            "expected_intent": item["expected_intent"],
            "expected_destination": item["expected_destination"],
            "grading_rule": item["grading_rule"],
            "raw_response": raw,
            "parsed_intent": parsed["intent"] if parsed else None,
            "parsed_destination": parsed.get("destination") if parsed else None,
            "parsed_query": parsed.get("query") if parsed else None,
            "latency_s": round(elapsed, 3),
            "json_valid": error is None,
            "error": error,
            **grading,
        }
        records.append(rec)

        status = "ERR" if error else ("OK " if grading.get("correct") or grading.get("safe_dispatch") or item["grading_rule"] == "bucket_only" else "X  ")
        print(f"[{i:2d}/{len(items)}] {status} {item['category']:26s} {elapsed:5.2f}s  U: {item['utterance']}")
        if error:
            print(f"           error: {error}")
        else:
            print(f"           -> intent={rec['parsed_intent']!r} destination={rec['parsed_destination']!r} query={rec['parsed_query']!r}")

    out_path = RESULTS_DIR / "transcript.json"
    out_path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"\nSaved raw transcript to {out_path}")
    print("Next: run summarize.py for the Table 4.4 numbers.")


if __name__ == "__main__":
    main()
