#!/bin/bash
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
INPUT="$HERE/../../benchmark_extraction/final_v2_hardened.xlsx"
V2ROOT="$HERE/../../benchmark_test_v2"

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

  local jf
  jf="$(ls -1 "$out"/runs/run_*.jsonl "$out"/raw/run_*.jsonl 2>/dev/null | tail -1)"
  
  if [ -n "$jf" ]; then
    echo "  found existing run $jf, resuming via backfill..."
    if [[ "$jf" == *"raw/"* ]]; then
      mkdir -p "$out/runs" && mv "$out"/raw/* "$out/runs/" 2>/dev/null && rmdir "$out/raw"
      jf="$(ls -1 "$out"/runs/run_*.jsonl 2>/dev/null | tail -1)"
    fi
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
run_one "deepseek/deepseek-v4-flash-0731" "deepseek_deepseek-v4-flash-0731" 180
