#!/usr/bin/env bash
# Score all four v2 runs against each task's own rubric (fixed_criteria_0_2_each),
# then build cross-model plots. This is the pass that should lower "easy A" rates
# by actually penalising the hardened distinctions.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
V2="$HERE/../../benchmark_test_v2"
WB="$HERE/../../benchmark_extraction/final_v2_hardened.xlsx"
OUT="$V2/cross_model_analysis_rubric"
export MPLCONFIGDIR="${TMPDIR:-/tmp}/mplconfig"
mkdir -p "$MPLCONFIGDIR"

cd "$HERE" || exit 1

score_one() {
  local jsonl="$1"
  echo "=================================================================="
  echo "RUBRIC-SCORING $jsonl  ($(date -u +%H:%M:%SZ))"
  echo "=================================================================="
  "$PY" -u score_and_report.py \
    --jsonl "$jsonl" \
    --label rubric \
    --rubric-source "$WB" \
    --sheet Core \
    2>&1 | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn\|Matplotlib\|font cache"
}

score_one "$V2/deepseek_deepseek-v4-pro/runs/run_20260727T164408Z.jsonl"
score_one "$V2/perplexity_sonar-pro-search/runs/run_20260729T150939Z.jsonl"
score_one "$V2/claude_opus-4.8/runs/run_20260729T191037Z.jsonl"
score_one "$V2/openai_gpt-5.5/runs/run_20260729T202153Z.jsonl"

echo "=================================================================="
echo "PLOTTING (rubric)"
echo "=================================================================="

S_SONAR="$V2/outputs/models/perplexity__sonar-pro-search/scores/scores_20260729T150939Z_rubric.jsonl"
S_DS="$V2/outputs/models/deepseek__deepseek-v4-pro/scores/scores_20260727T164408Z_rubric.jsonl"
S_OPUS="$V2/outputs/models/anthropic__claude-opus-4.8/scores/scores_20260729T191037Z_rubric.jsonl"
S_GPT="$V2/outputs/models/openai__gpt-5.5/scores/scores_20260729T202153Z_rubric.jsonl"

for f in "$S_SONAR" "$S_DS" "$S_OPUS" "$S_GPT"; do
  if [ ! -f "$f" ]; then
    echo "missing score file: $f"
    exit 1
  fi
done

"$PY" - <<'PY'
import json
from pathlib import Path
paths=[
 Path("../../benchmark_test_v2/outputs/models/deepseek__deepseek-v4-pro/scores/scores_20260727T164408Z_rubric.jsonl"),
 Path("../../benchmark_test_v2/outputs/models/perplexity__sonar-pro-search/scores/scores_20260729T150939Z_rubric.jsonl"),
 Path("../../benchmark_test_v2/outputs/models/anthropic__claude-opus-4.8/scores/scores_20260729T191037Z_rubric.jsonl"),
 Path("../../benchmark_test_v2/outputs/models/openai__gpt-5.5/scores/scores_20260729T202153Z_rubric.jsonl"),
]
for p in paths:
  rows=[json.loads(l) for l in open(p) if l.strip()]
  nulls=sum(1 for r in rows if r.get('score_coverage') is None)
  scored=[r['score_total'] for r in rows if r.get('score_coverage') is not None]
  mean=sum(scored)/len(scored) if scored else 0
  perfect=sum(1 for s in scored if s==10)
  print(f"  {p.parent.parent.name}: n={len(rows)} nulls={nulls} mean={mean:.2f} pct10={100*perfect/max(len(scored),1):.0f}%")
PY

"$PY" cross_model_plots.py \
  --out "$OUT" \
  --scores \
    "Sonar Pro=$S_SONAR" \
    "DeepSeek V4 Pro=$S_DS" \
    "Claude Opus 4.8=$S_OPUS" \
    "GPT-5.5=$S_GPT" \
  --runs \
    "Sonar Pro=$V2/perplexity_sonar-pro-search/runs/run_20260729T150939Z.jsonl" \
    "DeepSeek V4 Pro=$V2/deepseek_deepseek-v4-pro/runs/run_20260727T164408Z.jsonl" \
    "Claude Opus 4.8=$V2/claude_opus-4.8/runs/run_20260729T191037Z.jsonl" \
    "GPT-5.5=$V2/openai_gpt-5.5/runs/run_20260729T202153Z.jsonl" \
  2>&1 | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn\|Matplotlib\|font cache"

echo "RUBRIC SCORING + PLOTS COMPLETE ($(date -u +%H:%M:%SZ))"
echo "plots: $OUT"
