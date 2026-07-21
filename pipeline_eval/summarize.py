"""
Aggregate results/transcript.json into full-pipeline metrics and emit a
ready-to-paste LaTeX table (thesis S4.2.4 / tab:pipeline-metrics).

Usage:
    venv\\Scripts\\python summarize.py
"""

import json
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).parent
RESULTS_DIR = ROOT / "results"
TRANSCRIPT_PATH = RESULTS_DIR / "transcript.json"


def main():
    records = json.loads(TRANSCRIPT_PATH.read_text(encoding="utf-8"))
    n = len(records)

    vlm_records = [r for r in records if r["category"] == "vlm_query"]
    other_records = [r for r in records if r["category"] != "vlm_query"]
    n_vlm = len(vlm_records)
    n_other = len(other_records)

    mean_wer = mean(r["input_wer"] for r in records)

    graded = [r for r in other_records if r.get("correct") is not None]
    n_graded = len(graded)
    n_correct = sum(1 for r in graded if r["correct"])
    routing_accuracy = (n_correct / n_graded) if n_graded else float("nan")

    cascading = [r for r in records if r["cascading_error"] is not None]
    n_cascading = sum(1 for r in cascading if r["cascading_error"])
    cascading_rate = (n_cascading / len(cascading)) if cascading else float("nan")

    # Stricter variant: did the *decision* (intent + destination) actually
    # change, as opposed to only the free-text "query" field's wording?
    # cascading_error (above) is whole-JSON equality, so it also flags cases
    # where intent/destination are unchanged but the paraphrased query text
    # differs - a much lower-stakes kind of "error" worth separating out.
    n_cascading_strict = sum(
        1 for r in cascading
        if r["parsed_intent"] != r["ground_truth_parsed_intent"]
        or r["parsed_destination"] != r["ground_truth_parsed_destination"]
    )
    cascading_rate_strict = (n_cascading_strict / len(cascading)) if cascading else float("nan")

    vlm_graded = [r for r in vlm_records if r.get("vlm_correct") is not None]
    vlm_correct_n = sum(1 for r in vlm_graded if r["vlm_correct"])
    vlm_accuracy = (vlm_correct_n / len(vlm_graded)) if vlm_graded else float("nan")

    hallucination_probes = [r for r in vlm_records if r.get("vlm_hallucinated") is not None]
    n_hallucinated = sum(1 for r in hallucination_probes if r["vlm_hallucinated"])
    hallucination_rate = (n_hallucinated / len(hallucination_probes)) if hallucination_probes else float("nan")

    mean_stt_latency = mean(r["stt_latency_s"] for r in records)
    mean_router_latency = mean(r["router_latency_s"] for r in records)
    mean_vlm_latency = mean(r["vlm_latency_s"] for r in vlm_records if r["vlm_latency_s"] is not None) if vlm_records else float("nan")
    mean_tts_out_latency = mean(r["tts_out_latency_s"] for r in records)
    mean_total_latency = mean(r["total_latency_s"] for r in records)

    n_complete = sum(
        1 for r in records
        if r["response_text"] and Path(r["response_wav"]).exists()
    )
    completeness_pct = 100.0 * n_complete / n

    print("=" * 70)
    print("End-to-end pipeline (STT -> Router -> VLM -> TTS) evaluation summary")
    print("=" * 70)
    print(f"Total items:                        {n}  ({n_vlm} vlm_query / {n_other} other-intent)")
    print(f"Mean input WER (TTS-in -> STT):      {mean_wer*100:.1f}%")
    print(f"Recognized-text routing accuracy:    {routing_accuracy*100:.1f}% ({n_correct}/{n_graded})")
    print(f"Cascading routing-error rate (full JSON):        {cascading_rate*100:.1f}% ({n_cascading}/{len(cascading)})")
    print(f"Cascading routing-error rate (intent+dest only): {cascading_rate_strict*100:.1f}% ({n_cascading_strict}/{len(cascading)})")
    print(f"VLM answer accuracy (post-STT):      {vlm_accuracy*100:.1f}% ({vlm_correct_n}/{len(vlm_graded)})")
    print(f"VLM hallucination rate:              {hallucination_rate*100:.1f}% ({n_hallucinated}/{len(hallucination_probes)})")
    print(f"Mean STT latency:                    {mean_stt_latency:.3f} s")
    print(f"Mean router latency:                 {mean_router_latency:.3f} s")
    print(f"Mean VLM latency (vlm_query only):   {mean_vlm_latency:.3f} s")
    print(f"Mean response-TTS latency:            {mean_tts_out_latency:.3f} s")
    print(f"Mean total end-to-end latency:        {mean_total_latency:.3f} s")
    print(f"Response completeness (text+wav):     {completeness_pct:.1f}% ({n_complete}/{n})")
    print("=" * 70)

    summary = {
        "n_items": n,
        "n_vlm_query": n_vlm,
        "n_other_intent": n_other,
        "mean_input_wer": mean_wer,
        "routing_accuracy": routing_accuracy,
        "n_routing_graded": n_graded,
        "n_routing_correct": n_correct,
        "cascading_error_rate": cascading_rate,
        "n_cascading_checked": len(cascading),
        "n_cascading_errors": n_cascading,
        "cascading_error_rate_strict": cascading_rate_strict,
        "n_cascading_errors_strict": n_cascading_strict,
        "vlm_accuracy": vlm_accuracy,
        "n_vlm_graded": len(vlm_graded),
        "n_vlm_correct": vlm_correct_n,
        "vlm_hallucination_rate": hallucination_rate,
        "n_hallucination_probes": len(hallucination_probes),
        "n_hallucinated": n_hallucinated,
        "mean_stt_latency_s": mean_stt_latency,
        "mean_router_latency_s": mean_router_latency,
        "mean_vlm_latency_s": mean_vlm_latency,
        "mean_tts_out_latency_s": mean_tts_out_latency,
        "mean_total_latency_s": mean_total_latency,
        "response_completeness_pct": completeness_pct,
        "n_complete": n_complete,
    }
    (RESULTS_DIR / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    latex = f"""\\begin{{table}}[H]
  \\centering
  \\small
  \\caption{{\\textbf{{Preliminary -- measured}} end-to-end pipeline metrics: full
    round trip TTS(fabricated spoken input)$\\to$STT$\\to$router$\\to$VLM(for
    scene-understanding queries)$\\to$response$\\to$TTS, on a 13-item curated
    set (8 vlm\\_query / 5 other-intent), measured on the development
    workstation. Cascading routing-error rate isolates STT-induced routing
    changes from router errors proper (\\S\\ref{{sec:pipeline-eval}}).}}
  \\label{{tab:pipeline-metrics}}
  \\begin{{tabular}}{{@{{}}lc@{{}}}}
    \\toprule
    \\textbf{{Metric}} & \\textbf{{Measured value}} \\\\
    \\midrule
    Mean input WER (TTS-in $\\to$ STT)     & {mean_wer*100:.1f}\\% \\\\
    Recognized-text routing accuracy      & {routing_accuracy*100:.1f}\\% ({n_correct}/{n_graded}) \\\\
    Cascading error rate (full JSON incl.\\ query wording) & {cascading_rate*100:.1f}\\% ({n_cascading}/{len(cascading)}) \\\\
    Cascading error rate (intent+destination only) & {cascading_rate_strict*100:.1f}\\% ({n_cascading_strict}/{len(cascading)}) \\\\
    VLM answer accuracy (post-STT)        & {vlm_accuracy*100:.1f}\\% ({vlm_correct_n}/{len(vlm_graded)}) \\\\
    VLM hallucination rate                & {hallucination_rate*100:.1f}\\% ({n_hallucinated}/{len(hallucination_probes)}) \\\\
    Mean STT latency                      & {mean_stt_latency:.3f}~s \\\\
    Mean router latency                   & {mean_router_latency:.3f}~s \\\\
    Mean VLM latency (vlm\\_query only)    & {mean_vlm_latency:.3f}~s \\\\
    Mean response-TTS latency             & {mean_tts_out_latency:.3f}~s \\\\
    Mean total end-to-end latency         & {mean_total_latency:.3f}~s \\\\
    Response completeness (text \\& audio) & {completeness_pct:.1f}\\% ({n_complete}/{n}) \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""
    (RESULTS_DIR / "table_pipeline.tex").write_text(latex, encoding="utf-8")
    print(f"\nWrote {RESULTS_DIR / 'summary.json'} and {RESULTS_DIR / 'table_pipeline.tex'}")


if __name__ == "__main__":
    main()
