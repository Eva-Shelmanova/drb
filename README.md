# DeepResearch Benchmark (DRB)

Structured evaluation of LLM deep-research capability on **source-grounded** tasks that require resolving methodological distinctions (definitions, scopes, years, units) without trap labels.

Prompts are bilingual; **all reported runs use the Russian prompt**. Scoring is dual-mode on identical responses: generic LLM-as-a-judge vs. per-task rubrics.

## What’s in this repository

```
├── benchmark_extraction/     Task authoring materials and Core task sets (v1, hardened v2)
├── task_update/              Editor-plus-splice pipeline that produced the hardened Core set
├── benchmark_test/           v1 runs, scores, and early cross-model plots (4 models)
└── benchmark_test_v2/        Hardened Core evaluation (12 models)
    ├── <model>/runs/         Raw model outputs (161/161 per system)
    ├── outputs/models/       Per-model scores, plots, reports (generic + rubric)
    ├── cross_model_analysis_all/          Combined generic plots
    └── cross_model_analysis_rubric_all/   Combined rubric plots (paper figures)
```

`WORKLOG.md` records defects found while working in this tree and how to resume unfinished jobs.

## Models evaluated on hardened Core (v2)

| Model | OpenRouter slug | Tasks | Rubric mean (/10) |
|-------|-----------------|------:|------------------:|
| Sonar Pro Search | `perplexity/sonar-pro-search` | 161 | 8.96 |
| ThinkingMachines Inkling | `thinkingmachines/inkling` | 161 | 8.60 |
| Qwen3.7 Max | `qwen/qwen3.7-max` | 161 | 8.52 |
| Gemini 3.1 Pro | `google/gemini-3.1-pro-preview` | 161 | 8.50 |
| LongCat 2.0 | `meituan/longcat-2.0` | 161 | 8.43 |
| GLM 5.2 | `z-ai/glm-5.2` | 161 | 8.30 |
| GPT-5.5 | `openai/gpt-5.5` | 161 | 8.12 |
| DeepSeek V4 Pro | `deepseek/deepseek-v4-pro` | 161 | 8.05 |
| DeepSeek V4 Flash | `deepseek/deepseek-v4-flash-0731` | 161 | 8.04 |
| Kimi K2.6 | `moonshotai/kimi-k2.6` | 161 | 7.84 |
| Claude Opus 4.8 | `anthropic/claude-opus-4.8` | 161 | 5.69 |
| MiniMax M3 | `minimax/minimax-m3` | 161 | 5.63 |

Judge: DeepSeek V4 Pro at temperature 0.0, applied twice to every response (generic and task-rubric).

Combined figures live in `benchmark_test_v2/cross_model_analysis_rubric_all/` (domain / dimension small-multiples, overall ranking, heatmap, refusal analysis).

## Hardened task set (v2)

Same 161 Core tasks as v1, with three changes:

1. **Second methodological distinction** added to 159/161 tasks (editor proposes a sentence; code splices it; validators reject leaks and giveaways).
2. **Neutral wording** — the `Methodological trap:` label is gone; prompts say `Distinguish X from Y.`
3. **Rubrics updated** so Accuracy (and related criteria) score the new distinction in English and Russian.

An instruction that named an internal spreadsheet field never shown to the model was also removed; on matched prompts it raised DeepSeek refusal-shaped replies from 5% to 14%, so v1↔v2 score deltas are **not** pure difficulty effects.

## Reproducing scoring and plots

```bash
cd benchmark_test/scripts
# Requires OPENROUTER_API_KEY in the environment for fresh model runs.
# Scoring reuses existing run JSONL files:

./score_all_new_generic.sh   # per-model generic scores + combined plots
./score_all_new_rubric.sh    # per-model rubric scores + combined plots
```

Cross-model figure code: `benchmark_test/scripts/cross_model_plots.py`.  
Paper-table numbers: `benchmark_test/scripts/paper_tables.py`.

## Authors

- Eva Shelmanova (MEPhI)
- Gleb Skiba (Institute of Artificial Intelligence, MSU)

No other GitHub collaborators or co-authors are affiliated with this repository.
