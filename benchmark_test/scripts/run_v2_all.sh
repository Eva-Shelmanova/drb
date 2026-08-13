#!/bin/bash
# Generate the v2 benchmark runs, one model per invocation, then backfill.
#
# One invocation per model is required, not just preferred: run_id is computed
# once per process and the output filenames derive from it alone, so passing
# several --model values to one invocation makes them share a JSONL and
# overwrite each other's CSV and XLSX. Separate invocations also keep a provider
# outage on one model from taking the others with it.
#
# The first attempt at these runs lost 21 of DeepSeek's tasks and stalled Sonar
# at 36 of 161, entirely to `Failed to resolve 'openrouter.ai'` while the Mac
# slept. backfill.py is what covers that: it sweeps the failures repeatedly over
# hours, waiting for DNS between passes. Successful tasks are never re-run, so
# the sweeps are cheap.
#
# In-run backoff deliberately stays short. The runner doubles the delay on every
# attempt, so the obvious-looking --backoff-seconds 30 spends 30+60+120+240+480s
# on a task that fails all its retries: half an hour, on top of the timeouts, and
# the loop printed nothing while it waited. A base of 5s caps that at about 2.5
# minutes and leaves the long outages to backfill, where waiting is free.
#
# caffeinate only prevents *idle* sleep. Closing the lid still sleeps the
# machine, so keep it open and on power for the duration.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
PY="/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
INPUT="$HERE/../../benchmark_extraction/final_v2_hardened.xlsx"
V2ROOT="$HERE/../../benchmark_test_v2"

# Wait for name resolution before starting a model, so a run does not open by
# burning its first tasks against a dead network.
wait_dns() {
  local waited=0
  while ! "$PY" -c "import socket; socket.getaddrinfo('openrouter.ai',443)" 2>/dev/null; do
    [ "$waited" -ge 3600 ] && { echo "network down >1h, giving up"; return 1; }
    echo "  waiting for network (${waited}s)"; sleep 30; waited=$((waited+30))
  done
  return 0
}

# Number of task records already written for a model, complete or failed.
records_for() {
  cat "$1"/runs/run_*.jsonl "$1"/raw/run_*.jsonl 2>/dev/null | wc -l | tr -d ' '
}

run_one() {
  local slug="$1" dir="$2" timeout="$3"
  local out="$V2ROOT/$dir"
  echo "=================================================================="
  echo "START $slug -> $dir  ($(date -u +%H:%M:%SZ))"
  echo "=================================================================="

  # Any existing run is resumed rather than regenerated. Successful responses are
  # the expensive part, and backfill now fills in unattempted tasks as well as
  # failed ones, so a run stopped at task 65 of 161 keeps those 65.
  local have
  have="$(records_for "$out")"
  if [ "$have" -gt 0 ]; then
    echo "  found $have existing records, resuming via backfill instead of regenerating"
  else
    wait_dns || return 1
    "$PY" -u -m src.runner \
      --input "$INPUT" \
      --sheet Core \
      --model "$slug" \
      --retries 5 \
      --backoff-seconds 5 \
      --timeout "$timeout" \
      --output-dir "$out" 2>&1 | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn"
  fi

  if [ -d "$out/raw" ]; then
    mkdir -p "$out/runs" && mv "$out"/raw/* "$out/runs/" 2>/dev/null && rmdir "$out/raw"
  fi

  local jf
  jf="$(ls -1 "$out"/runs/run_*.jsonl 2>/dev/null | tail -1)"
  if [ -n "$jf" ]; then
    echo "--- completing $slug (retries failures, runs anything unattempted) ---"
    "$PY" -u backfill.py --run-jsonl "$jf" --input "$INPUT" --timeout "$timeout" 2>&1 \
      | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn"
  fi
  echo "DONE $slug ($(date -u +%H:%M:%SZ))"
}

# The third argument is the per-request timeout. The default of 600s is eleven
# times Sonar's slowest v1 task, so a hung socket sat for ten minutes before the
# retry fired; that is what stalled the first v2 attempt at task 2, while the
# identical request run by hand answered in 44s. Each model instead gets roughly
# twice its v1 p90 (Sonar 39s, Opus 31s, DeepSeek 122s, GPT-5.5 147s), which is
# far above any real response and short enough that a dead connection is
# recycled quickly rather than burning the run's time budget.
cd "$HERE" || exit 1
run_one deepseek/deepseek-v4-pro      deepseek_deepseek-v4-pro     300
run_one perplexity/sonar-pro-search   perplexity_sonar-pro-search  180
run_one anthropic/claude-opus-4.8     claude_opus-4.8              180
run_one openai/gpt-5.5                openai_gpt-5.5               360
echo "ALL FOUR MODELS COMPLETE ($(date -u +%H:%M:%SZ))"
