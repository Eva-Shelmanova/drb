#!/usr/bin/env python3
"""Run scoring in parallel for the completed models to save time."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

# Paths
HERE = Path(__file__).parent.resolve()
PY = "/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
WB = HERE / "../../benchmark_extraction/final_v2_hardened.xlsx"

# Models (slugs) and their relative run folder names
MODELS_TO_SCORE = {
    "z-ai/glm-5.2": "z-ai_glm-5.2/runs/run_20260812T190243Z.jsonl",
    "deepseek/deepseek-v4-flash-0731": "deepseek_deepseek-v4-flash-0731/runs/run_20260812T191010Z.jsonl",
    "minimax/minimax-m3": "minimax_minimax-m3/runs/run_20260812T190641Z.jsonl",
    "qwen/qwen3.7-max": "qwen_qwen3.7-max/runs/run_20260812T193145Z.jsonl",
    "thinkingmachines/inkling": "thinkingmachines_inkling/runs/run_20260812T190643Z.jsonl",
    "meituan/longcat-2.0": "meituan_longcat-2.0/runs/run_20260812T193142Z.jsonl",
    "google/gemini-3.1-pro-preview": "google_gemini-3.1-pro-preview/runs/run_20260812T193143Z.jsonl",
}


def score_model(slug: str, relative_run_path: str):
    run_file = HERE / "../../benchmark_test_v2" / relative_run_path
    if not run_file.exists():
        print(f"[{slug}] Run file does not exist: {run_file}", flush=True)
        return

    # Determine outputs directory to place logs (with double underscores)
    model_folder = slug.replace("/", "__")
    log_dir = HERE / "../../benchmark_test_v2/outputs/models" / model_folder / "scores"
    log_dir.mkdir(parents=True, exist_ok=True)

    generic_log = log_dir / "scoring_generic_log.txt"
    rubric_log = log_dir / "scoring_rubric_log.txt"

    print(f"[{slug}] Starting GENERIC scoring...", flush=True)
    with open(generic_log, "w", encoding="utf-8") as f_out:
        # Run generic scoring with -u to make output unbuffered
        cmd_generic = [
            PY,
            "-u",
            "score_and_report.py",
            "--jsonl",
            str(run_file),
            "--label",
            "generic",
        ]
        res = subprocess.run(cmd_generic, cwd=HERE, stdout=f_out, stderr=subprocess.STDOUT)
        if res.returncode != 0:
            print(f"[{slug}] GENERIC scoring failed! See {generic_log}", flush=True)
            return
    print(f"[{slug}] Finished GENERIC scoring successfully.", flush=True)

    print(f"[{slug}] Starting RUBRIC scoring...", flush=True)
    with open(rubric_log, "w", encoding="utf-8") as f_out:
        # Run rubric scoring with -u to make output unbuffered
        cmd_rubric = [
            PY,
            "-u",
            "score_and_report.py",
            "--jsonl",
            str(run_file),
            "--label",
            "rubric",
            "--rubric-source",
            str(WB),
            "--sheet",
            "Core",
        ]
        res = subprocess.run(cmd_rubric, cwd=HERE, stdout=f_out, stderr=subprocess.STDOUT)
        if res.returncode != 0:
            print(f"[{slug}] RUBRIC scoring failed! See {rubric_log}", flush=True)
            return
    print(f"[{slug}] Finished RUBRIC scoring successfully.", flush=True)


def main():
    print(f"Starting parallel scoring for {len(MODELS_TO_SCORE)} models...", flush=True)
    with ThreadPoolExecutor(max_workers=len(MODELS_TO_SCORE)) as executor:
        futures = {
            executor.submit(score_model, slug, relative_run_path): slug
            for slug, relative_run_path in MODELS_TO_SCORE.items()
        }
        for future in futures:
            slug = futures[future]
            try:
                future.result()
            except Exception as e:
                print(f"[{slug}] Scoring crashed with exception: {e}", flush=True)
    print("All parallel scoring completed!", flush=True)


if __name__ == "__main__":
    sys.exit(main())
