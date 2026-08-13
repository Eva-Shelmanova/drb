#!/usr/bin/env python3
"""Supervise run_v2_all.sh: restart it whenever it stalls or dies, until done.

The v2 runs keep stalling for one reason. The Mac sleeps, the in-flight socket
dies with it, and the request never returns: `caffeinate -s` only inhibits system
sleep on AC power, so on battery the machine sleeps regardless and the run sits on
a dead connection. The last stall cost two hours and advanced four tasks.

A read timeout should catch that and mostly does, but not reliably across a
suspend, so this watches the only signal that cannot lie: whether new records are
landing on disk. If none arrive for --stall-minutes, the pipeline is killed and
relaunched. That is cheap because backfill.py resumes, so a restart re-runs at
most the single task that was in flight.

Run it instead of launch_v2.py:
    python watchdog.py
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
V2ROOT = HERE / ".." / ".." / "benchmark_test_v2"
LOG = Path("/tmp/v2_run.log")
EXPECTED = 161

MODEL_DIRS = [
    "deepseek_deepseek-v4-pro",
    "perplexity_sonar-pro-search",
    "claude_opus-4.8",
    "openai_gpt-5.5",
]


def ok_counts() -> dict[str, int]:
    """Records with status ok per model. This is the real progress signal."""
    counts = {}
    for name in MODEL_DIRS:
        model_dir = V2ROOT / name
        total = 0
        for sub in ("runs", "raw"):
            directory = model_dir / sub
            if not directory.is_dir():
                continue
            for path in directory.glob("run_*.jsonl"):
                with open(path, encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            if json.loads(line).get("status") == "ok":
                                total += 1
                        except json.JSONDecodeError:
                            # A record can be half-written when we look.
                            pass
        counts[name] = total
    return counts


def all_done(counts: dict[str, int]) -> bool:
    return all(v >= EXPECTED for v in counts.values())


def start() -> subprocess.Popen:
    with open(LOG, "ab") as log:
        log.write(f"\n=== watchdog starting pipeline {time.strftime('%H:%M:%SZ', time.gmtime())} ===\n".encode())
        return subprocess.Popen(
            ["caffeinate", "-i", "-s", "bash", str(HERE / "run_v2_all.sh")],
            cwd=str(HERE),
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )


def stop(proc: subprocess.Popen) -> None:
    """Kill the whole pipeline. Its children hold the dead socket, not the parent."""
    if proc.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    for _ in range(10):
        if proc.poll() is not None:
            return
        time.sleep(1)
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait(timeout=30)


def log_line(message: str) -> None:
    stamp = time.strftime("%H:%M:%SZ", time.gmtime())
    print(f"[watchdog {stamp}] {message}", flush=True)
    with open(LOG, "ab") as fh:
        fh.write(f"[watchdog {stamp}] {message}\n".encode())


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stall-minutes", type=float, default=12.0,
                    help="restart if no new ok record lands in this long")
    ap.add_argument("--poll-seconds", type=float, default=60.0)
    ap.add_argument("--max-restarts", type=int, default=100)
    args = ap.parse_args()

    counts = ok_counts()
    log_line(f"starting: {counts}")
    if all_done(counts):
        log_line("all four models already complete, nothing to do")
        return 0

    proc = start()
    log_line(f"pipeline pid {proc.pid}")

    last_total = sum(counts.values())
    last_progress = time.time()
    restarts = 0

    while True:
        time.sleep(args.poll_seconds)

        counts = ok_counts()
        total = sum(counts.values())

        if total > last_total:
            log_line(f"progress {last_total} -> {total} ok records")
            last_total = total
            last_progress = time.time()

        if all_done(counts):
            log_line(f"ALL MODELS COMPLETE: {counts}")
            stop(proc)
            return 0

        died = proc.poll() is not None
        stalled = (time.time() - last_progress) > args.stall_minutes * 60

        if died or stalled:
            if restarts >= args.max_restarts:
                log_line(f"hit --max-restarts {args.max_restarts}, giving up at {counts}")
                stop(proc)
                return 1
            why = "pipeline exited" if died else f"no progress for {args.stall_minutes:.0f}m"
            restarts += 1
            log_line(f"{why}; restart #{restarts} (at {total} ok records)")
            stop(proc)
            time.sleep(5)
            proc = start()
            last_progress = time.time()


if __name__ == "__main__":
    sys.exit(main())
