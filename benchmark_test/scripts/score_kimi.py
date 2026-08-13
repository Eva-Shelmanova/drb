#!/usr/bin/env python3
"""Run generic and rubric scoring for Kimi K2.6 concurrently in the background."""

import subprocess
import sys
from pathlib import Path

# Paths
HERE = Path(__file__).parent.resolve()
PY = "/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
WB = HERE / "../../benchmark_extraction/final_v2_hardened.xlsx"
KIMI_RUN = HERE / "../../benchmark_test_v2/moonshotai_kimi-k2.6/runs/run_20260812T193140Z.jsonl"


def main():
    if not KIMI_RUN.exists():
        print(f"Kimi run file does not exist: {KIMI_RUN}")
        return 1

    # Determine outputs directory to place logs
    log_dir = HERE / "../../benchmark_test_v2/outputs/models/moonshotai__kimi-k2.6/scores"
    log_dir.mkdir(parents=True, exist_ok=True)

    generic_log = log_dir / "scoring_generic_log.txt"
    rubric_log = log_dir / "scoring_rubric_log.txt"

    print("Starting Kimi K2.6 GENERIC scoring...")
    generic_proc = subprocess.Popen(
        [
            PY,
            "-u",
            "score_and_report.py",
            "--jsonl",
            str(KIMI_RUN),
            "--label",
            "generic",
        ],
        cwd=HERE,
        stdout=open(generic_log, "w", encoding="utf-8"),
        stderr=subprocess.STDOUT,
    )

    print("Starting Kimi K2.6 RUBRIC scoring...")
    rubric_proc = subprocess.Popen(
        [
            PY,
            "-u",
            "score_and_report.py",
            "--jsonl",
            str(KIMI_RUN),
            "--label",
            "rubric",
            "--rubric-source",
            str(WB),
            "--sheet",
            "Core",
        ],
        cwd=HERE,
        stdout=open(rubric_log, "w", encoding="utf-8"),
        stderr=subprocess.STDOUT,
    )

    print("Kimi scoring started in background processes.")
    print(f"Generic log: {generic_log}")
    print(f"Rubric log: {rubric_log}")

    # Wait for both processes
    generic_code = generic_proc.wait()
    print(f"Kimi GENERIC scoring finished with exit code: {generic_code}")

    rubric_code = rubric_proc.wait()
    print(f"Kimi RUBRIC scoring finished with exit code: {rubric_code}")


if __name__ == "__main__":
    sys.exit(main())
