#!/usr/bin/env bash
# Score all four v2 runs (generic judge — matches how v1 cmp plots were produced),
# then build the cross-model analysis figures.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
V2="$HERE/../../benchmark_test_v2"
WB="$HERE/../../benchmark_extraction/final_v2_hardened.xlsx"
OUT="$V2/cross_model_analysis"
export MPLCONFIGDIR="${TMPDIR:-/tmp}/mplconfig"
mkdir -p "$MPLCONFIGDIR"

cd "$HERE" || exit 1

score_one() {
  local jsonl="$1"
  echo "=================================================================="
  echo "SCORING $jsonl  ($(date -u +%H:%M:%SZ))"
  echo "=================================================================="
  "$PY" -u score_and_report.py --jsonl "$jsonl" --label generic 2>&1 \
    | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn\|Matplotlib\|font cache"
}

score_one "$V2/deepseek_deepseek-v4-pro/runs/run_20260727T164408Z.jsonl"
score_one "$V2/perplexity_sonar-pro-search/runs/run_20260729T150939Z.jsonl"
score_one "$V2/claude_opus-4.8/runs/run_20260729T191037Z.jsonl"
score_one "$V2/openai_gpt-5.5/runs/run_20260729T202153Z.jsonl"

echo "=================================================================="
echo "PLOTTING"
echo "=================================================================="

# score_and_report writes under <jsonl>/../../outputs/models/<slug>/scores/
find_score() {
  local slug_folder="$1" run_id="$2"
  local p="$V2/outputs/models/$slug_folder/scores/scores_${run_id}_generic.jsonl"
  if [ -f "$p" ]; then echo "$p"; return; fi
  # fallback: any scores_*_generic.jsonl for this slug
  ls -1 "$V2/outputs/models/$slug_folder/scores/"scores_*_generic.jsonl 2>/dev/null | tail -1
}

S_SONAR="$(find_score perplexity__sonar-pro-search 20260729T150939Z)"
S_DS="$(find_score deepseek__deepseek-v4-pro 20260727T164408Z)"
S_OPUS="$(find_score anthropic__claude-opus-4.8 20260729T191037Z)"
S_GPT="$(find_score openai__gpt-5.5 20260729T202153Z)"

echo "scores:"
echo "  sonar  $S_SONAR"
echo "  deepseek $S_DS"
echo "  opus   $S_OPUS"
echo "  gpt    $S_GPT"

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

echo "ALL SCORING + PLOTS COMPLETE ($(date -u +%H:%M:%SZ))"
echo "plots: $OUT"
