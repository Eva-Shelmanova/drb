#!/usr/bin/env bash
# Score all completed runs (rubric judge) for both original and new models,
# then build the combined rubric cross-model analysis figures.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PY="/Users/evashelmanova/Documents/IAI MSU/materials/sources_extracted/.venv/bin/python"
V2="$HERE/../../benchmark_test_v2"
WB="$HERE/../../benchmark_extraction/final_v2_hardened.xlsx"
OUT="$V2/cross_model_analysis_rubric_all"
export MPLCONFIGDIR="${TMPDIR:-/tmp}/mplconfig"
mkdir -p "$MPLCONFIGDIR"

cd "$HERE" || exit 1

score_one() {
  local jsonl="$1"
  if [ -z "$jsonl" ] || [ ! -f "$jsonl" ]; then
    echo "WARNING: run file not found, skipping scoring..."
    return 1
  fi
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

# Find latest run for a model directory
find_run() {
  local dir_name="$1"
  ls -1 "$V2/$dir_name/runs/"run_*.jsonl 2>/dev/null | tail -1
}

# Find latest score file for a model folder
find_score() {
  local slug_folder="$1"
  ls -1 "$V2/outputs/models/$slug_folder/scores/"scores_*_rubric.jsonl 2>/dev/null | tail -1
}

echo "Finding latest run files..."
R_SONAR=$(find_run "perplexity_sonar-pro-search")
R_DS=$(find_run "deepseek_deepseek-v4-pro")
R_OPUS=$(find_run "claude_opus-4.8")
R_GPT=$(find_run "openai_gpt-5.5")

R_GLM=$(find_run "z-ai_glm-5.2")
R_KIMI=$(find_run "moonshotai_kimi-k2.6")
R_DS_FLASH=$(find_run "deepseek_deepseek-v4-flash-0731")
R_MINIMAX=$(find_run "minimax_minimax-m3")
R_QWEN=$(find_run "qwen_qwen3.7-max")
R_INKLING=$(find_run "thinkingmachines_inkling")
R_LONGCAT=$(find_run "meituan_longcat-2.0")
R_GEMINI=$(find_run "google_gemini-3.1-pro-preview")

echo "=================================================================="
echo "RUBRIC SCORING ALL RUNS"
echo "=================================================================="
score_one "$R_SONAR"
score_one "$R_DS"
score_one "$R_OPUS"
score_one "$R_GPT"

score_one "$R_GLM"
score_one "$R_KIMI"
score_one "$R_DS_FLASH"
score_one "$R_MINIMAX"
score_one "$R_QWEN"
score_one "$R_INKLING"
score_one "$R_LONGCAT"
score_one "$R_GEMINI"

echo "=================================================================="
echo "FINDING SCORE FILES"
echo "=================================================================="
S_SONAR=$(find_score "perplexity__sonar-pro-search")
S_DS=$(find_score "deepseek__deepseek-v4-pro")
S_OPUS=$(find_score "anthropic__claude-opus-4.8")
S_GPT=$(find_score "openai__gpt-5.5")

S_GLM=$(find_score "z-ai__glm-5.2")
S_KIMI=$(find_score "moonshotai__kimi-k2.6")
S_DS_FLASH=$(find_score "deepseek__deepseek-v4-flash-0731")
S_MINIMAX=$(find_score "minimax__minimax-m3")
S_QWEN=$(find_score "qwen__qwen3.7-max")
S_INKLING=$(find_score "thinkingmachines__inkling")
S_LONGCAT=$(find_score "meituan__longcat-2.0")
S_GEMINI=$(find_score "google__gemini-3.1-pro-preview")

echo "Scores found:"
echo "  Sonar Pro: $S_SONAR"
echo "  DeepSeek V4 Pro: $S_DS"
echo "  Claude Opus 4.8: $S_OPUS"
echo "  GPT-5.5: $S_GPT"
echo "  GLM 5.2: $S_GLM"
echo "  Kimi K2.6: $S_KIMI"
echo "  DeepSeek V4 Flash: $S_DS_FLASH"
echo "  MiniMax M3: $S_MINIMAX"
echo "  Qwen3.7 Max: $S_QWEN"
echo "  Inkling: $S_INKLING"
echo "  LongCat 2.0: $S_LONGCAT"
echo "  Gemini 3.1 Pro: $S_GEMINI"

# Prepare list of arguments for plotting
SCORE_ARGS=()
RUN_ARGS=()

add_model() {
  local name="$1" score="$2" run="$3"
  if [ -n "$score" ] && [ -f "$score" ] && [ -n "$run" ] && [ -f "$run" ]; then
    SCORE_ARGS+=("$name=$score")
    RUN_ARGS+=("$name=$run")
  else
    echo "Skipping $name (score or run file missing)"
  fi
}

add_model "Sonar Pro" "$S_SONAR" "$R_SONAR"
add_model "DeepSeek V4 Pro" "$S_DS" "$R_DS"
add_model "Claude Opus 4.8" "$S_OPUS" "$R_OPUS"
add_model "GPT-5.5" "$S_GPT" "$R_GPT"
add_model "GLM 5.2" "$S_GLM" "$R_GLM"
add_model "Kimi K2.6" "$S_KIMI" "$R_KIMI"
add_model "DeepSeek V4 Flash" "$S_DS_FLASH" "$R_DS_FLASH"
add_model "MiniMax M3" "$S_MINIMAX" "$R_MINIMAX"
add_model "Qwen3.7 Max" "$S_QWEN" "$R_QWEN"
add_model "Inkling" "$S_INKLING" "$R_INKLING"
add_model "LongCat 2.0" "$S_LONGCAT" "$R_LONGCAT"
add_model "Gemini 3.1 Pro" "$S_GEMINI" "$R_GEMINI"

echo "=================================================================="
echo "RUNNING STATISTICS TABLE"
echo "=================================================================="
"$PY" - <<'PY'
import json
from pathlib import Path
import os

V2 = Path("../../benchmark_test_v2")
models = [
    ("deepseek__deepseek-v4-pro", "scores_*_rubric.jsonl"),
    ("perplexity__sonar-pro-search", "scores_*_rubric.jsonl"),
    ("anthropic__claude-opus-4.8", "scores_*_rubric.jsonl"),
    ("openai__gpt-5.5", "scores_*_rubric.jsonl"),
    ("z-ai__glm-5.2", "scores_*_rubric.jsonl"),
    ("moonshotai__kimi-k2.6", "scores_*_rubric.jsonl"),
    ("deepseek__deepseek-v4-flash-0731", "scores_*_rubric.jsonl"),
    ("minimax__minimax-m3", "scores_*_rubric.jsonl"),
    ("qwen__qwen3.7-max", "scores_*_rubric.jsonl"),
    ("thinkingmachines__inkling", "scores_*_rubric.jsonl"),
    ("meituan__longcat-2.0", "scores_*_rubric.jsonl"),
    ("google__gemini-3.1-pro-preview", "scores_*_rubric.jsonl")
]

for folder, pattern in models:
    dir_path = V2 / "outputs/models" / folder / "scores"
    if not dir_path.exists():
        continue
    files = list(dir_path.glob(pattern))
    if not files:
        continue
    p = sorted(files, key=os.path.getmtime)[-1]
    rows = [json.loads(l) for l in open(p) if l.strip()]
    nulls = sum(1 for r in rows if r.get('score_coverage') is None)
    scored = [r['score_total'] for r in rows if r.get('score_coverage') is not None]
    mean = sum(scored) / len(scored) if scored else 0
    perfect = sum(1 for s in scored if s == 10)
    print(f"  {folder}: n={len(rows)} nulls={nulls} mean={mean:.2f} pct10={100*perfect/max(len(scored),1):.0f}%")
PY

echo "=================================================================="
echo "GENERATING COMBINED PLOTS (RUBRIC)"
echo "=================================================================="
"$PY" cross_model_plots.py \
  --out "$OUT" \
  --scores "${SCORE_ARGS[@]}" \
  --runs "${RUN_ARGS[@]}" \
  2>&1 | grep --line-buffered -v "NotOpenSSLWarning\|warnings.warn\|Matplotlib\|font cache"

echo "RUBRIC SCORING + PLOTS COMPLETE ($(date -u +%H:%M:%SZ))"
echo "plots: $OUT"
