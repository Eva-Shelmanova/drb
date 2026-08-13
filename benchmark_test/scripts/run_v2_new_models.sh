#!/bin/bash
# Generate the v2 benchmark runs for newly requested models, one model per invocation, then backfill.
set -u

HERE="$(cd "$(dirname "$0")" && pwd)"
PY="/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
INPUT="$HERE/../../benchmark_extraction/final_v2_hardened.xlsx"
V2ROOT="$HERE/../../benchmark_test_v2"

# Wait for name resolution before starting a model
wait_dns() {
  local waited=0
  while ! "$PY" -c "import socket; socket.getaddrinfo('openrouter.ai',443)" 2>/dev/null; do
    [ "$waited" -ge 3600 ] && { echo "network down >1h, giving up"; return 1; }
    echo "  waiting for network (${waited}s)"; sleep 30; waited=$((waited+30))
  done
  return 0
}

run_one() {
  local slug="$1" dir="$2" timeout="$3"
  local out="$V2ROOT/$dir"
  echo "=================================================================="
  echo "START $slug -> $dir  ($(date -u +%H:%M:%SZ))"
  echo "=================================================================="

  # If there is already a run inside runs/, resume it
  local jf
  jf="$(ls -1 "$out"/runs/run_*.jsonl 2>/dev/null | tail -1)"
  
  if [ -n "$jf" ]; then
    echo "  found existing run $jf, resuming via backfill..."
  else
    wait_dns || return 1
    # Run a fresh runner run
    "$PY" -u -m src.runner \
      --input "$INPUT" \
      --sheet Core \
      --model "$slug" \
      --retries 5 \
      --backoff-seconds 5 \
      --timeout "$timeout" \
      --output-dir "$out" 2>&1 | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn"
      
    if [ -d "$out/raw" ]; then
      mkdir -p "$out/runs" && mv "$out"/raw/* "$out/runs/" 2>/dev/null && rmdir "$out/raw"
    fi
    jf="$(ls -1 "$out"/runs/run_*.jsonl 2>/dev/null | tail -1)"
  fi

  if [ -n "$jf" ]; then
    echo "--- completing $slug (retries failures, runs anything unattempted) ---"
    "$PY" -u backfill.py --run-jsonl "$jf" --input "$INPUT" --timeout "$timeout" 2>&1 \
      | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn"
  fi
  echo "DONE $slug ($(date -u +%H:%M:%SZ))"
}

cd "$HERE" || exit 1

# List of new models to run
run_one "z-ai/glm-5.2" "z-ai_glm-5.2" 300
run_one "moonshotai/kimi-k2.6" "moonshotai_kimi-k2.6" 300
run_one "deepseek/deepseek-v4-pro-0813" "deepseek_deepseek-v4-pro-0813" 300
run_one "deepseek/deepseek-v4-flash-0731" "deepseek_deepseek-v4-flash-0731" 180
run_one "minimax/minimax-m3" "minimax_minimax-m3" 300
run_one "qwen/qwen3.7-max" "qwen_qwen3.7-max" 300
run_one "thinkingmachines/inkling" "thinkingmachines_inkling" 360
run_one "meituan/longcat-2.0" "meituan_longcat-2.0" 300
run_one "google/gemini-3.1-pro-preview" "google_gemini-3.1-pro-preview" 360

echo "ALL NEW MODELS COMPLETE ($(date -u +%H:%M:%SZ))"
