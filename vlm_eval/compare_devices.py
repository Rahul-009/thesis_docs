"""
Compare CPU-only vs GPU-offloaded Moondream inference latency/timeout
behaviour, using results/transcript_gpu.json and results/transcript_cpu.json
(produced by `eval_moondream.py --device gpu` / `--device cpu`).

Confirms correctness parity is unaffected by device placement (same
weights, greedy/temperature=0 decoding) and quantifies the latency gap that
motivates the Hailo-8L/accelerator discussion in Chapter 8's future work.

Usage:
    venv\\Scripts\\python compare_devices.py
"""
import json
from pathlib import Path
from statistics import mean, median

ROOT = Path(__file__).parent
RESULTS_DIR = ROOT / "results"


def load(device):
    path = RESULTS_DIR / f"transcript_{device}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def split_cold_warm(records):
    """First question asked about a given image ('cold', no cached image
    encoding to reuse) vs subsequent questions on the same already-seen
    image ('warm', llama.cpp/Ollama can reuse the cached image-token KV
    state since the [img-0] prefix is identical to the previous request)."""
    seen = set()
    cold, warm = [], []
    for r in records:
        if r["image"] not in seen:
            cold.append(r)
            seen.add(r["image"])
        else:
            warm.append(r)
    return cold, warm


def stats(records):
    ok = [r for r in records if not r["error"]]
    latencies = [r["latency_s"] for r in ok]
    n_timeout = sum(1 for r in records if r["timed_out"])
    n_correct = sum(1 for r in ok if r["correct"])
    return {
        "n": len(records),
        "n_ok": len(ok),
        "mean_latency_s": mean(latencies) if latencies else float("nan"),
        "median_latency_s": median(latencies) if latencies else float("nan"),
        "min_latency_s": min(latencies) if latencies else float("nan"),
        "max_latency_s": max(latencies) if latencies else float("nan"),
        "timeout_rate_pct": 100.0 * n_timeout / len(records) if records else float("nan"),
        "accuracy_pct": 100.0 * n_correct / len(ok) if ok else float("nan"),
    }


def main():
    gpu = load("gpu")
    cpu = load("cpu")
    gs, cs = stats(gpu), stats(cpu)

    gpu_cold, gpu_warm = split_cold_warm(gpu)
    cpu_cold, cpu_warm = split_cold_warm(cpu)
    gcs, gws = stats(gpu_cold), stats(gpu_warm)
    ccs, cws = stats(cpu_cold), stats(cpu_warm)

    # Sanity check: device placement should not change what the model says,
    # only how fast it says it (same weights, temperature=0 greedy decoding).
    mismatches = []
    for g, c in zip(gpu, cpu):
        if g["image"] != c["image"] or g["question"] != c["question"]:
            continue
        if g.get("model_answer") != c.get("model_answer"):
            mismatches.append((g["image"], g["question"]))

    print("=" * 68)
    print("CPU vs GPU inference comparison (Moondream, same 28-item VQA set)")
    print("=" * 68)
    print(f"{'Metric':<28s}{'GPU (RTX 3060)':>18s}{'CPU-only':>18s}")
    print(f"{'Mean latency (s)':<28s}{gs['mean_latency_s']:>18.2f}{cs['mean_latency_s']:>18.2f}")
    print(f"{'Median latency (s)':<28s}{gs['median_latency_s']:>18.2f}{cs['median_latency_s']:>18.2f}")
    gpu_minmax = f"{gs['min_latency_s']:.2f}/{gs['max_latency_s']:.2f}"
    cpu_minmax = f"{cs['min_latency_s']:.2f}/{cs['max_latency_s']:.2f}"
    print(f"{'Min / Max latency (s)':<28s}{gpu_minmax:>18s}{cpu_minmax:>18s}")
    print(f"{'Timeout rate (>8s)':<28s}{gs['timeout_rate_pct']:>17.1f}%{cs['timeout_rate_pct']:>17.1f}%")
    print(f"{'Answer accuracy':<28s}{gs['accuracy_pct']:>17.1f}%{cs['accuracy_pct']:>17.1f}%")
    speedup = cs["mean_latency_s"] / gs["mean_latency_s"] if gs["mean_latency_s"] else float("nan")
    print(f"\nGPU speedup over CPU: {speedup:.1f}x (mean latency)")
    print(f"Answer mismatches between devices: {len(mismatches)}/{len(gpu)}")
    if mismatches:
        for img, q in mismatches:
            print(f"  - {img}: {q}")

    print("\n--- Cold (first question per new image) vs warm (follow-up question, cached) ---")
    print(f"{'':<28s}{'GPU cold':>12s}{'GPU warm':>12s}{'CPU cold':>12s}{'CPU warm':>12s}")
    print(f"{'Mean latency (s)':<28s}{gcs['mean_latency_s']:>12.2f}{gws['mean_latency_s']:>12.2f}{ccs['mean_latency_s']:>12.2f}{cws['mean_latency_s']:>12.2f}")
    print(f"{'Timeout rate (>8s)':<28s}{gcs['timeout_rate_pct']:>11.1f}%{gws['timeout_rate_pct']:>11.1f}%{ccs['timeout_rate_pct']:>11.1f}%{cws['timeout_rate_pct']:>11.1f}%")
    print("=" * 68)

    summary = {
        "gpu": gs, "cpu": cs, "speedup_gpu_over_cpu": speedup, "answer_mismatches": mismatches,
        "gpu_cold": gcs, "gpu_warm": gws, "cpu_cold": ccs, "cpu_warm": cws,
    }
    (RESULTS_DIR / "device_comparison.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    latex = f"""\\begin{{table}}[H]
  \\centering
  \\caption{{Moondream inference latency: GPU-offloaded vs CPU-only, measured
    on the development workstation (Intel Core i9-12900H CPU / NVIDIA RTX
    3060 GPU), same 28-item VQA set, identical answer content on both
    devices (wording occasionally differs due to floating-point kernel
    differences between backends).}}
  \\label{{tab:vlm-cpu-gpu}}
  \\begin{{tabular}}{{@{{}}lcc@{{}}}}
    \\toprule
    \\textbf{{Metric}} & \\textbf{{GPU (RTX 3060)}} & \\textbf{{CPU-only}} \\\\
    \\midrule
    Mean response latency  & {gs['mean_latency_s']:.2f}~s & {cs['mean_latency_s']:.2f}~s \\\\
    Median response latency & {gs['median_latency_s']:.2f}~s & {cs['median_latency_s']:.2f}~s \\\\
    Mean latency, cold (new scene)  & {gcs['mean_latency_s']:.2f}~s & {ccs['mean_latency_s']:.2f}~s \\\\
    Mean latency, warm (follow-up)  & {gws['mean_latency_s']:.2f}~s & {cws['mean_latency_s']:.2f}~s \\\\
    Timeout rate ($>$8~s)   & {gs['timeout_rate_pct']:.1f}\\% & {cs['timeout_rate_pct']:.1f}\\% \\\\
    Answer accuracy          & {gs['accuracy_pct']:.1f}\\% & {cs['accuracy_pct']:.1f}\\% \\\\
    \\bottomrule
  \\end{{tabular}}
\\end{{table}}
"""
    (RESULTS_DIR / "table_cpu_vs_gpu.tex").write_text(latex, encoding="utf-8")
    print(f"\nWrote results/device_comparison.json and results/table_cpu_vs_gpu.tex")


if __name__ == "__main__":
    main()
