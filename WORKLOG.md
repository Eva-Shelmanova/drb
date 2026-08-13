# Work log

What has been done to this repository, what was found along the way, and how to
pick the work back up. The other READMEs describe components; this one describes
the sequence and the reasoning, including the parts that are unresolved.

Read `README.md` for the repository layout and `task_update/README.md` for the
hardening pipeline in detail.

---

## Current state

| Piece | State |
|---|---|
| `benchmark_extraction/final.xlsx` (v1) | 161 tasks, `source_scope` sentence removed, trap label intact |
| `benchmark_extraction/final_v2_hardened.xlsx` (v2) | 161 tasks, 159 with an added distinction, no trap label, no `source_scope` |
| `benchmark_test/` (v1 scores) | 4 models × 161, complete, but see "The v1 rubric gap" below |
| `benchmark_test_v2/` (v2 generation) | Complete. **12 models** × 161/161 ok |
| Scoring of v2 (generic) | Complete. Combined plots in `cross_model_analysis_all/` |
| Scoring of v2 (task rubric) | Complete. Combined plots in `cross_model_analysis_rubric_all/` |

Nothing is in flight. Criterion-valid headline ranking under task-specific
rubrics (mean /10): Sonar Pro Search 8.96, Inkling 8.60, Qwen3.7 Max 8.52,
Gemini 3.1 Pro 8.50, LongCat 2.0 8.43, GLM 5.2 8.30, GPT-5.5 8.12,
DeepSeek V4 Pro 8.05, DeepSeek V4 Flash 8.04, Kimi K2.6 7.84,
Claude Opus 4.8 5.69, MiniMax M3 5.63. Generic judging on the same responses
is higher by ~0.4–1.1 points; treat generic as an upper bound, not the primary
result.

Next work is paper writing and settling the historical v1 rubric gap if v1
numbers need to be cited as rubric-valid.

---

## What was done, in order

### 1. Hardening the task set (commit `e9a780f`)

Each task already contained one boundary confusion. The goal was to add a second
source-supported one per task, so a careful reader could still answer but a
careless one could not.

The pipeline in `task_update/` does this with `deepseek/deepseek-v4-flash`. The
model never rewrites a prompt; it returns only a replacement boundary sentence,
which code splices into place, so prompt structure cannot drift. Every edit
passes validation gates before being written: the new distinction must be
genuinely new rather than a recombination of words already present, distractors
must not restate or partially match the gold value, and difficulty must not
regress.

**Result: 159 of 161.** Five passes, about $0.31. The two survivors,
`CORE-POL-40` and `BND-CORE-PAIR-013`, exhaust the distinctions their sources
support; the model was given an explicit path to decline rather than pad, and
took it. They are written up in `task_update/out/NEEDS_MANUAL_AUTHORING.md`.

Two design choices are worth preserving. Feeding each row its own prior
rejection reasons back into the retry prompt stops the model re-proposing an
attempt already rejected, which is what recovered the late rows. And an empty
`optional_distractors` list is always accepted: where the gold answer is a
country list or a pair of rounded figures, every plausible wrong option restates
it, so the distinction is kept and the distractors dropped.

### 2. Removing the trap label (same commit)

v1 prompts introduced the confusion with `Methodological trap:`. Naming the trap
tells the model under test that the question contains a trick, which is the
thing being tested. All 161 v2 prompts state the distinctions flatly instead
(`Distinguish X from Y.` / `Различайте ...`), in both languages. Deterministic,
no model calls: `task_update/neutralise_prompts.py`.

v1 keeps its label, deliberately — it is the historical artifact.

### 3. Removing the `source_scope` sentence (commit `cb4b0e2`)

Every prompt carried *"Use `source_scope` only to locate the relevant row, note,
paragraph, or table; do not infer beyond it."* That names a spreadsheet column
the benchmarked model never receives. It also suppresses answers: over the same
161 tasks, DeepSeek V4 Pro produced refusal-shaped replies for 14% of prompts
carrying the sentence against 5% without it.

The four scored runs were produced from a working copy with the sentence already
removed, but that removal was never committed. The committed v1 was therefore
**not** the file that produced the published scores, and the README's
reproducibility claim was false until this commit.

`task_update/strip_source_scope.py` removes it and proves the result:
`--verify-against <run>.jsonl` compares each stripped prompt to the prompt that
run actually sent. All 161 prompts of all four scored runs reproduce
byte-for-byte. The rubric keeps its `source_scope` references, which is correct,
since the judge does see the column.

### 4. v2 generation runs (complete)

Decision taken: **treat v2 as a new generation.** Present v2 numbers standalone,
make no delta claims against v1. Three things changed at once between the task
sets — the added distinction, the removed label, and rewritten rubric bodies —
and the v1 baseline has the problem described next.

All four models finished at 161/161 ok (watchdog confirmed 2026-07-29 ~23:54Z).
Generation artifacts: `benchmark_test_v2/<model>/runs/`. Failures during the
run were DNS/sleep related and were repaired with `backfill.py` / `run_v2_all.sh`.

### 5. v2 scoring (complete)

Two judge modes on the same responses, scorer `deepseek/deepseek-v4-pro` at
temperature 0:

- **Generic** (`*_generic.jsonl`): empty workbook rubric → hardcoded five
  dimension names. Means /10: Sonar 9.58, DeepSeek 9.10, GPT-5.5 9.07, Opus 6.76.
  Plots: `benchmark_test_v2/cross_model_analysis/`.
- **Task-specific rubric** (`*_rubric.jsonl`): per-task criteria from
  `final_v2_hardened.xlsx`. Means /10: Sonar 8.96, GPT-5.5 8.12, DeepSeek 8.05,
  Opus 5.69. Plots: `benchmark_test_v2/cross_model_analysis_rubric/`.

Paired generic−rubric deltas are +0.63 to +1.07 points. Report rubric-scored v2
as the criterion-valid estimate; generic is an upper bound / legacy comparator.
Null scores from parse misses were repaired with `rescore_nulls_and_plot.sh`
(0 nulls remain in both modes).

---

## The v1 rubric gap (unresolved)

`score_and_report.py` reads each task's rubric from
`<model>/results/run_<id>.csv`. **That directory does not exist for any model,
and no `results/` path was ever committed.** The two surviving run CSVs have no
rubric column at all. Yet all 161×4 scores are fully populated.

So one of two things is true, and the repository cannot distinguish them:

1. Scoring ran against rubric-bearing CSVs that were never committed — the same
   pattern as the uncommitted clean `final.xlsx`.
2. Scoring ran with an empty rubric, and those scores reflect the judge's priors
   on five dimension names rather than the sheet's criteria.

This is why v2 is being treated as a new generation rather than decomposed
against v1. Any attribution of a v1→v2 difference to "rubric strictness" would
be unsound until this is settled.

**To settle it:** fix the `results/` path so the rubric provably reaches the
judge, then score a handful of tasks twice, once with the rubric and once
without. If the rubric does not move scores, that tells you what the v1 numbers
were measuring regardless of which history is true.

---

## Defects found in the existing code

Recorded because each was invisible until it caused, or nearly caused, damage.

**`write_xlsx` rejected dicts** (fixed, `7527c03`). `token_usage` and
`raw_response_json` are dicts; openpyxl refuses them. Every run had always died
on its final step. Invisible because JSONL is written per task and CSV completes
first — which is why the repo has `.jsonl` and `.csv` run files but no `.xlsx`.

**`run_id` does not include the model** (not fixed; worked around). Output
filenames derive from `run_id`, which is computed once per process, while the
model loop runs inside that process. Passing several `--model` values to one
invocation makes them share a JSONL and overwrite each other's CSV and XLSX.
Before the xlsx fix this crashed loudly on model 1; after it, it corrupts
silently. **Always run one model per invocation.**

**`retry_tasks.py` is unusable here.** It requires Python 3.10 (this environment
is 3.9, which is why the runner works and this does not), and it hardcodes paths
to `scripts/outputs/raw/`, so it cannot see `benchmark_test_v2/`. Replaced by
`backfill.py`.

**`score_and_report.py` imports matplotlib**, which is absent from
`requirements.txt` and not installed. Scoring will fail on import until it is.

**Duplicate task name.** 161 rows carry 160 unique names: `CORE-POL-01` appears
as both `Core-batch1-task1` and `Core-batch3-task4`. Pre-existing. Join on
`task_id`, never on task name.

**Two task-id schemes.** Older runs write `Core-batch1-task1-...`, newer ones
`Core-1-task1-...` for the same task. Normalise by stripping `batch` before
joining run records to sheet rows.

---

## Why the v2 runs keep failing

Every failure so far is `Failed to resolve 'openrouter.ai'` — DNS dying while
the Mac sleeps. Not rate limits, not the API key, not the models. Successful
tasks are unaffected and failures are recorded per task, so nothing is
corrupted; the runs simply lose whatever they attempt while the machine is down.

`caffeinate -i` is not enough: it blocks idle sleep but not lid-close. **Keep the
lid open and the machine on power for the duration.** No retry policy can span a
multi-hour sleep.

Mitigations now in the tooling: five retries at 30s backoff for brief gaps, a
DNS wait before each model starts, and `backfill.py` sweeping failures in
repeated passes over hours for the long gaps.

---

## How to resume (if re-running or extending)

v2 generation and both scoring passes are finished. Re-running is safe but
should not be needed unless regenerating a model or extending the task set.

From `benchmark_test/scripts`, with `OPENROUTER_API_KEY` set:

```bash
./run_v2_all.sh                  # generation; skips complete 161/161 runs
./score_v2_and_plot.sh           # generic judge + cross-model plots
./score_v2_rubric_and_plot.sh    # task-rubric judge + cross-model plots
```

To repair a single run by hand:

```bash
python backfill.py \
  --run-jsonl ../../benchmark_test_v2/<model>/runs/run_<id>.jsonl \
  --input ../../benchmark_extraction/final_v2_hardened.xlsx
```

Successful tasks are never re-run, so sweeps cost nothing for completed work.

**Budget (historical).** Roughly $32 for four models × 161 tasks at then-current
pricing, of which GPT-5.5 was about $20 and DeepSeek about $0.48. Failed calls
return no tokens and cost nothing. Note that `estimated_cost` is zero in every
v1 record because the price table was missing for those models.

**Prompt column.** Runs send `final_prompt_text_ru`. The English column has never
been sent to any model.

---

## Conventions

- `final.xlsx` is only ever edited deterministically, by a script that can prove
  its output against the run records. The hardening pipeline never writes to it.
- Model output always lands in a new file; nothing is edited in place except by
  `backfill.py`, which replaces failed records within a run it is given.
- v2 results go to `benchmark_test_v2/`, never overwriting `benchmark_test/`.
- Do not compare v2 scores against v1 scores as a delta. The prompts, the label
  and the rubrics all changed together, and the v1 baseline is uncertain.
