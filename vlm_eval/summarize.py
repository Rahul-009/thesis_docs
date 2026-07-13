"""
Aggregate results/transcript.json (+ optional results/relevance_scores.json)
into the five Table 4.2 metrics and emit a ready-to-paste LaTeX table.

Answer relevance is a human Likert (1-5) judgement by design (thesis
S4.3, tab:vlm-metrics), so it is not computed automatically here. Provide
results/relevance_scores.json as a JSON list of integers (1-5), one per
non-error transcript record in order, e.g.:

    [5, 4, 5, 3, 4, 5, ...]

If that file is absent, the relevance row is left blank and flagged.

Usage:
    venv\\Scripts\\python summarize.py
"""
import json
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).parent
RESULTS_DIR = ROOT / "results"
TRANSCRIPT_PATH = RESULTS_DIR / "transcript.json"
RELEVANCE_PATH = RESULTS_DIR / "relevance_scores.json"


def main():
    records = json.loads(TRANSCRIPT_PATH.read_text(encoding="utf-8"))
    n = len(records)
    ok_records = [r for r in records if not r["error"]]

    latencies = [r["latency_s"] for r in ok_records]
    mean_latency = mean(latencies) if latencies else float("nan")

    n_correct = sum(1 for r in ok_records if r["correct"])
    accuracy = 100.0 * n_correct / len(ok_records) if ok_records else float("nan")

    probes = [r for r in ok_records if r["is_hallucination_probe"]]
    n_halluc = sum(1 for r in probes if r["hallucinated"])
    halluc_rate = 100.0 * n_halluc / len(probes) if probes else float("nan")

    n_timeout = sum(1 for r in records if r["timed_out"])
    timeout_rate = 100.0 * n_timeout / n if n else float("nan")

    relevance_note = "not scored (see results/relevance_scores.json)"
    mean_relevance = None
    if RELEVANCE_PATH.exists():
        scores = json.loads(RELEVANCE_PATH.read_text(encoding="utf-8"))
        if len(scores) == len(ok_records):
            mean_relevance = mean(scores)
            relevance_note = f"{mean_relevance:.2f}/5 (n={len(scores)}, manual Likert)"
        else:
            relevance_note = (
                f"MISMATCH: {len(scores)} scores for {len(ok_records)} non-error answers "
                "- fix relevance_scores.json"
            )

    print("=" * 60)
    print("Moondream VLM evaluation summary")
    print("=" * 60)
    print(f"Total queries:          {n}")
    print(f"Errored queries:        {n - len(ok_records)}")
    print(f"Mean response latency:  {mean_latency:.2f} s")
    print(f"Answer accuracy:        {accuracy:.1f}%  ({n_correct}/{len(ok_records)})")
    print(f"Hallucination rate:     {halluc_rate:.1f}%  ({n_halluc}/{len(probes)} absent-object probes)")
    print(f"Timeout rate (>{records[0].get('timeout_s', 8)}s):  {timeout_rate:.1f}%  ({n_timeout}/{n})")
    print(f"Answer relevance (1-5): {relevance_note}")
    print("=" * 60)

    summary = {
        "n_queries": n,
        "n_errors": n - len(ok_records),
        "mean_latency_s": mean_latency,
        "answer_accuracy_pct": accuracy,
        "hallucination_rate_pct": halluc_rate,
        "timeout_rate_pct": timeout_rate,
        "mean_relevance_1to5": mean_relevance,
    }
    (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    relevance_cell = f"{mean_relevance:.2f}" if mean_relevance is not None else "TBD"
    latex = f"""\\begin{{table}}[H]
  \\centering
  \\caption{{Moondream VLM scene-understanding metrics, measured on a
    {n}-item curated VQA set ({len(set(r['image'] for r in records))} indoor
    scene images, {n} question/answer pairs) served locally via Ollama.}}
  \\label{{tab:vlm-metrics}}
  \\begin{{tabular}}{{@{{}}lc@{{}}}}
    \\toprule
    \\textbf{{Metric}} & \\textbf{{Measured value}} \\\\
    \\midrule
    Mean response latency        & {mean_latency:.2f}~s (CPU-only, single query) \\\\
    Answer accuracy              & {accuracy:.1f}\\% ({n_correct}/{len(ok_records)}) \\\\
    Answer relevance (1--5)      & {relevance_cell} \\\\
    Hallucination rate           & {halluc_rate:.1f}\\% ({n_halluc}/{len(probes)} absent-object probes) \\\\
    Timeout rate ($>$8~s)        & {timeout_rate:.1f}\\% ({n_timeout}/{n}) \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""
    (RESULTS_DIR / "table_4_2.tex").write_text(latex, encoding="utf-8")
    print(f"\nWrote results/summary.json and results/table_4_2.tex")


if __name__ == "__main__":
    main()
