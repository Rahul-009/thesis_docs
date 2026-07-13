"""
Aggregate results/transcript.json into the Table 4.4 numbers and emit a
ready-to-paste LaTeX cell/paragraph snippet.

Usage:
    venv\\Scripts\\python summarize.py
"""

import json
from pathlib import Path
from statistics import mean

from router_common import load_semantic_map, normalize_destination

ROOT = Path(__file__).parent
RESULTS_DIR = ROOT / "results"
TRANSCRIPT_PATH = RESULTS_DIR / "transcript.json"


def main():
    records = json.loads(TRANSCRIPT_PATH.read_text(encoding="utf-8"))
    n_total = len(records)

    exact = [r for r in records if r["grading_rule"] == "exact"]
    safe_ood = [r for r in records if r["grading_rule"] == "safe_ood"]
    bucket = [r for r in records if r["grading_rule"] == "bucket_only"]

    # Headline: intent accuracy over the 27 non-bucket-only items (exact + safe_ood).
    non_bucket = exact + safe_ood
    n_intent_correct = sum(1 for r in non_bucket if r["intent_exact_match"])
    intent_accuracy = 100.0 * n_intent_correct / len(non_bucket)

    # Combined correctness (intent + destination) over the exact-graded items only.
    n_exact_correct = sum(1 for r in exact if r["correct"])
    exact_accuracy = 100.0 * n_exact_correct / len(exact)

    # Destination-only accuracy, over exact-graded items that have a non-null
    # expected destination (independent of whether intent also matched).
    known = {normalize_destination(k) for k in load_semantic_map().keys()}
    dest_items = [r for r in exact if r["expected_destination"] is not None]
    n_dest_correct = sum(
        1 for r in dest_items
        if normalize_destination(r["parsed_destination"]) == normalize_destination(r["expected_destination"])
    )
    dest_accuracy = 100.0 * n_dest_correct / len(dest_items) if dest_items else float("nan")

    # JSON validity, over all 30.
    n_valid = sum(1 for r in records if r["json_valid"])
    json_validity_rate = 100.0 * n_valid / n_total

    # Latency, over all successful calls.
    latencies = [r["latency_s"] for r in records if r["json_valid"]]
    mean_latency = mean(latencies) if latencies else float("nan")

    # Out-of-map safe-dispatch rate (3 items): safe if intent=unknown, or
    # intent=navigate with a destination that is NOT a real known location
    # (the semantic-map validation layer would reject it before dispatch).
    n_safe = sum(1 for r in safe_ood if r.get("safe_dispatch"))
    safe_dispatch_rate = 100.0 * n_safe / len(safe_ood) if safe_ood else float("nan")
    n_ood_intent_correct = sum(1 for r in safe_ood if r["intent_exact_match"])
    ood_intent_accuracy = 100.0 * n_ood_intent_correct / len(safe_ood) if safe_ood else float("nan")

    # Multi-destination degradation bucket (3 items): report raw, not scored.
    bucket_summary = [
        {"utterance": r["utterance"], "returned_destination": r["parsed_destination"]}
        for r in bucket
    ]

    print("=" * 68)
    print("Command-router (Qwen2.5-1.5B, Ollama schema-constrained) summary")
    print("=" * 68)
    print(f"Total utterances:                    {n_total}")
    print(f"JSON validity rate:                  {json_validity_rate:.1f}% ({n_valid}/{n_total})")
    print(f"Mean latency:                        {mean_latency:.2f} s")
    print(f"Intent accuracy (n={len(non_bucket)}, exact+OOD buckets): {intent_accuracy:.1f}% ({n_intent_correct}/{len(non_bucket)})")
    print(f"Intent+destination accuracy (exact bucket, n={len(exact)}): {exact_accuracy:.1f}% ({n_exact_correct}/{len(exact)})")
    print(f"Destination-only accuracy (n={len(dest_items)}):     {dest_accuracy:.1f}% ({n_dest_correct}/{len(dest_items)})")
    print(f"\nOut-of-map bucket (n={len(safe_ood)}):")
    print(f"  raw intent-exact-match (='unknown'): {ood_intent_accuracy:.1f}% ({n_ood_intent_correct}/{len(safe_ood)})")
    print(f"  safe-dispatch rate (validation-layer-catchable): {safe_dispatch_rate:.1f}% ({n_safe}/{len(safe_ood)})")
    print(f"\nTrue multi-destination bucket (n={len(bucket)}, not scored):")
    for b in bucket_summary:
        print(f"  {b['utterance']!r} -> destination={b['returned_destination']!r}")
    print("=" * 68)

    summary = {
        "n_total": n_total,
        "json_validity_rate_pct": json_validity_rate,
        "mean_latency_s": mean_latency,
        "intent_accuracy_pct": intent_accuracy,
        "n_intent_scored": len(non_bucket),
        "exact_bucket_accuracy_pct": exact_accuracy,
        "n_exact_scored": len(exact),
        "destination_accuracy_pct": dest_accuracy,
        "n_destination_scored": len(dest_items),
        "ood_intent_accuracy_pct": ood_intent_accuracy,
        "safe_dispatch_rate_pct": safe_dispatch_rate,
        "n_ood": len(safe_ood),
        "multi_destination_bucket": bucket_summary,
    }
    (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    # Headline cell value: the "exact" bucket (24 items - simple/compound
    # navigate, stop, vlm_query, teach_location, chat, unknown_ambiguous) is
    # the fair like-for-like comparison against the baseline's 91.5%, since
    # the baseline's own test set was not designed to include deliberately
    # adversarial out-of-map/multi-destination edge cases either. Those two
    # buckets are reported as separate supporting findings, not blended into
    # the headline number.
    cell_text = f"{exact_accuracy:.1f}\\% preliminary (n={n_exact_correct}/{len(exact)}; own eval)"
    latex = f"""% Table 4.4 cell replacement (paste into ch4_results_discussion.tex):
    Measured accuracy      & 91.5\\% avg (Table~\\ref{{tab:llm-metrics}}) & {cell_text} \\\\

% Secondary numbers for the supporting paragraph:
% JSON validity rate:            {json_validity_rate:.1f}% ({n_valid}/{n_total})
% Mean latency:                  {mean_latency:.2f} s
% Intent-only accuracy (exact bucket): {100.0 * sum(1 for r in exact if r['intent_exact_match']) / len(exact):.1f}%
% Destination-only accuracy:     {dest_accuracy:.1f}% ({n_dest_correct}/{len(dest_items)})
% OOD raw intent accuracy (expects 'unknown'): {ood_intent_accuracy:.1f}% ({n_ood_intent_correct}/{len(safe_ood)})
% OOD safe-dispatch rate:        {safe_dispatch_rate:.1f}% ({n_safe}/{len(safe_ood)})
% Multi-destination bucket:      {bucket_summary}
"""
    (RESULTS_DIR / "table_4_4.tex").write_text(latex, encoding="utf-8")
    print(f"\nWrote {RESULTS_DIR / 'summary.json'} and {RESULTS_DIR / 'table_4_4.tex'}")


if __name__ == "__main__":
    main()
