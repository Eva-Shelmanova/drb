"""Complete an existing run in place: retry its failures and run what it never reached.

`retry_tasks.py` cannot be used for the v2 runs: it requires Python 3.10 (the
environment here is 3.9) and it hardcodes its paths to `scripts/outputs/raw/`,
while the v2 runs live under `benchmark_test_v2/<model>/`. This does the same
job against an explicit run file.

It exists because of how the v2 runs fail. The failures are not model refusals
or bad tasks; they are `Failed to resolve 'openrouter.ai'`, produced when the
Mac sleeps mid-run. A sleep lasts far longer than any per-request backoff can
cover, so the fix is not a longer backoff inside one attempt but repeated passes
spread over hours, each waiting for DNS to come back before spending calls.

It also resumes. Tasks the run never attempted, because it was interrupted or the
machine was shut down, are treated exactly like failed ones and filled in against
the workbook's full task list. That makes a partial run worth keeping instead of
regenerating, so stopping a run costs at most the task in flight.

Successful tasks are never re-run, so repeated passes cost nothing for work
already done, and the script is safe to run against a completed run.

Usage:
  python backfill.py --run-jsonl ../../benchmark_test_v2/<model>/runs/run_<id>.jsonl \
      --input ../../benchmark_extraction/final_v2_hardened.xlsx
"""
from __future__ import annotations

import argparse
import json
import socket
import time
from pathlib import Path

from dotenv import load_dotenv

from src import loader
from src.config import DEFAULT_PROMPT_FIELD, get_api_key, get_model_config
from src.openrouter_client import OpenRouterClient
from src.utils import write_csv, write_xlsx


def dns_ok(host: str = "openrouter.ai") -> bool:
    try:
        socket.getaddrinfo(host, 443)
        return True
    except socket.gaierror:
        return False


def wait_for_dns(max_wait: float, poll: float = 30.0) -> bool:
    """Block until the host resolves again, or give up after max_wait seconds."""
    waited = 0.0
    while not dns_ok():
        if waited >= max_wait:
            return False
        print(f"  network down, waiting {poll:.0f}s (waited {waited:.0f}s)", flush=True)
        time.sleep(poll)
        waited += poll
    return True


def read_records(jsonl_path: Path) -> dict[str, dict]:
    records: dict[str, dict] = {}
    if not jsonl_path.exists():
        return records
    with open(jsonl_path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                r = json.loads(line)
                records[r["task_id"]] = r
    return records


def pending_task_ids(jsonl_path: Path, ordered_ids: list[str]) -> list[str]:
    """Tasks still owed a good response: failed ones, plus ones never attempted.

    Interrupted runs are the reason the second half matters. A run killed at task
    65 of 161 leaves 96 tasks with no record at all, and replacing only what is
    already in the file would leave them missing forever.
    """
    done = read_records(jsonl_path)
    return [t for t in ordered_ids if done.get(t, {}).get("status") != "ok"]


# Mirrors src.runner._result_to_summary_row: the heavy fields stay out of the
# CSV and XLSX so the summaries remain readable.
_HEAVY_FIELDS = ("raw_response_json", "prompt", "response_text")


def _summary(record: dict) -> dict:
    return {k: v for k, v in record.items() if k not in _HEAVY_FIELDS}


def merge(jsonl_path: Path, updates: dict, ordered_ids: list[str]) -> None:
    """Rewrite the run's three artifacts, adding new rows as well as replacing.

    The CSV and XLSX are regenerated from the merged records rather than patched,
    so they cannot drift from the JSONL and are correct even when absent.
    """
    records = read_records(jsonl_path)
    records.update(updates)

    known = set(ordered_ids)
    rows = [records[t] for t in ordered_ids if t in records]
    rows += [r for tid, r in records.items() if tid not in known]

    with open(jsonl_path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    summaries = [_summary(r) for r in rows]
    if summaries:
        write_csv(jsonl_path.with_suffix(".csv"), summaries)
        write_xlsx(jsonl_path.with_suffix(".xlsx"), summaries)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run-jsonl", type=Path, required=True)
    ap.add_argument("--input", type=Path, required=True)
    ap.add_argument("--model", default=None)
    ap.add_argument("--prompt-field", default=DEFAULT_PROMPT_FIELD)
    ap.add_argument("--max-tokens", type=int, default=None)
    ap.add_argument("--timeout", type=int, default=900)
    ap.add_argument("--retries", type=int, default=3)
    ap.add_argument("--backoff", type=float, default=15.0)
    ap.add_argument("--passes", type=int, default=6, help="how many sweeps to attempt")
    ap.add_argument("--wait-between", type=float, default=600.0)
    ap.add_argument("--dns-wait", type=float, default=3600.0)
    args = ap.parse_args()

    load_dotenv()
    api_key = get_api_key()
    if not api_key:
        print("OPENROUTER_API_KEY is required.")
        return 2
    if not args.run_jsonl.exists():
        print(f"missing run file: {args.run_jsonl}")
        return 2

    with open(args.run_jsonl, encoding="utf-8") as fh:
        model_slug = args.model or json.loads(fh.readline()).get("model", "")
    try:
        cfg = get_model_config(model_slug)
        extra_body, max_tokens = cfg.extra_body, args.max_tokens or cfg.max_tokens
    except ValueError:
        extra_body, max_tokens = None, args.max_tokens or 16000

    from src.runner import _execute_single

    client = OpenRouterClient(api_key=api_key, timeout_seconds=args.timeout)
    all_tasks = loader.load_tasks(input_path=args.input, sheet="Core")
    task_map = {t.task_id: t for t in all_tasks}
    ordered_ids = [t.task_id for t in all_tasks]

    have = read_records(args.run_jsonl)
    good = sum(1 for r in have.values() if r.get("status") == "ok")
    print(f"run   : {args.run_jsonl}")
    print(f"model : {model_slug}")
    print(f"state : {good}/{len(ordered_ids)} already ok, resuming the rest")

    for p in range(1, args.passes + 1):
        todo = pending_task_ids(args.run_jsonl, ordered_ids)
        if not todo:
            print(f"\npass {p}: nothing left to backfill")
            break
        print(f"\npass {p}/{args.passes}: {len(todo)} task(s) to run")

        if not wait_for_dns(args.dns_wait):
            print("  network still down after the DNS wait, stopping")
            return 1

        repl = {}
        for i, tid in enumerate(todo, 1):
            print(f"  [{i}/{len(todo)}] {tid}", flush=True)
            result = _execute_single(
                task=task_map[tid],
                model_slug=model_slug,
                prompt_field=args.prompt_field,
                dry_run=False,
                client=client,
                retries=args.retries,
                backoff_seconds=args.backoff,
                temperature=0.2,
                max_tokens=max_tokens,
                extra_body=extra_body,
            )
            row = result.to_dict()
            row.update(model=model_slug, run_id=args.run_jsonl.stem.replace("run_", ""))
            for k in ("sheet_name", "task_number", "task_name", "global_domain", "task_family", "task_type"):
                row[k] = getattr(task_map[tid], k, "")
            repl[tid] = row
            print(f"      -> {result.status}", flush=True)

            # Persist after every task. The whole point of resuming is that an
            # interruption costs at most the task in flight, not the pass.
            merge(args.run_jsonl, repl, ordered_ids)

        got = sum(1 for r in repl.values() if r["status"] == "ok")
        print(f"  pass {p}: recovered {got}/{len(todo)}")

        if got < len(todo) and p < args.passes:
            print(f"  waiting {args.wait_between:.0f}s before the next pass")
            time.sleep(args.wait_between)

    left = pending_task_ids(args.run_jsonl, ordered_ids)
    print(f"\nremaining failures: {len(left)}")
    return 0 if not left else 1


if __name__ == "__main__":
    raise SystemExit(main())
