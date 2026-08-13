#!/usr/bin/env bash
# Fill null dimension scores left by the generic pass, then rebuild cross-model plots.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
V2="$HERE/../../benchmark_test_v2"
OUT="$V2/cross_model_analysis"
export MPLCONFIGDIR="${TMPDIR:-/tmp}/mplconfig"
mkdir -p "$MPLCONFIGDIR"
cd "$HERE" || exit 1

rescore() {
  local jsonl="$1"
  echo "=================================================================="
  echo "RESCORE-NULLS $jsonl  ($(date -u +%H:%M:%SZ))"
  echo "=================================================================="
  "$PY" -u score_and_report.py --jsonl "$jsonl" --label generic --rescore-nulls 2>&1 \
    | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn\|Matplotlib\|font cache"
}

rescore "$V2/deepseek_deepseek-v4-pro/runs/run_20260727T164408Z.jsonl"
rescore "$V2/perplexity_sonar-pro-search/runs/run_20260729T150939Z.jsonl"
rescore "$V2/claude_opus-4.8/runs/run_20260729T191037Z.jsonl"
rescore "$V2/openai_gpt-5.5/runs/run_20260729T202153Z.jsonl"

echo "=================================================================="
echo "REPLOTTING"
echo "=================================================================="

S_SONAR="$V2/outputs/models/perplexity__sonar-pro-search/scores/scores_20260729T150939Z_generic.jsonl"
S_DS="$V2/outputs/models/deepseek__deepseek-v4-pro/scores/scores_20260727T164408Z_generic.jsonl"
S_OPUS="$V2/outputs/models/anthropic__claude-opus-4.8/scores/scores_20260729T191037Z_generic.jsonl"
S_GPT="$V2/outputs/models/openai__gpt-5.5/scores/scores_20260729T202153Z_generic.jsonl"

"$PY" - <<'PY'
import json
from pathlib import Path
paths=[
 Path("../../benchmark_test_v2/outputs/models/deepseek__deepseek-v4-pro/scores/scores_20260727T164408Z_generic.jsonl"),
 Path("../../benchmark_test_v2/outputs/models/perplexity__sonar-pro-search/scores/scores_20260729T150939Z_generic.jsonl"),
 Path("../../benchmark_test_v2/outputs/models/anthropic__claude-opus-4.8/scores/scores_20260729T191037Z_generic.jsonl"),
 Path("../../benchmark_test_v2/outputs/models/openai__gpt-5.5/scores/scores_20260729T202153Z_generic.jsonl"),
]
for p in paths:
  rows=[json.loads(l) for l in open(p) if l.strip()]
  nulls=sum(1 for r in rows if r.get('score_coverage') is None)
  scored=[r['score_total'] for r in rows if r.get('score_coverage') is not None]
  mean=sum(scored)/len(scored) if scored else 0
  print(f"  {p.parent.parent.name}: {nulls} nulls left, mean={mean:.2f}")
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

echo "NULL RESCORE + PLOTS COMPLETE ($(date -u +%H:%M:%SZ))"
