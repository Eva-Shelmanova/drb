"""
Automated rubric scorer + report generator for DeepResearch Benchmark.

Usage:
    python score_and_report.py --jsonl outputs/raw/run_XXXX.jsonl
    python score_and_report.py --jsonl outputs/raw/run_XXXX.jsonl --rescore-nulls
    python score_and_report.py --jsonl outputs/raw/run_XXXX.jsonl --rescore-long

Pass --rubric-source to score against each task's own criteria:
    python score_and_report.py --jsonl run.jsonl \
        --rubric-source ../../benchmark_extraction/final_v2_hardened.xlsx --label rubric

The rubrics live only in the source workbook; no run artefact carries them. Without
--rubric-source the judge receives an empty rubric and falls back to grading the
five generic dimensions, which is how every pre-2026-07-29 score was produced.

Output structure (model-specific):
    outputs/models/<model_slug>/
        scores/scores_<run_id>.jsonl
        scores/scores_<run_id>.csv
        report/report_<run_id>.md
        plots/plots_<run_id>/  (PNG plots)
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import openpyxl
import requests
from dotenv import load_dotenv

load_dotenv()

DIMENSIONS = ["Coverage", "Accuracy", "Reasoning", "Use of Evidence", "Clarity and Structure"]
MAX_DIM_SCORE = 2
MAX_TOTAL_SCORE = len(DIMENSIONS) * MAX_DIM_SCORE  # 10

# Used when no per-task rubric is attached (the "generic" scoring path that
# produced the published v1 figures). Newer judge models refuse an empty
# rubric section; this is the fallback they must score against instead.
GENERIC_RUBRIC = """\
**Coverage**
- 2: Addresses all parts of the research question with the required answer unit and relevant context.
- 1: Addresses the main question but omits a required element, comparison, or caveat.
- 0: Misses the core question or answers a different one.

**Accuracy**
- 2: Key facts, figures, dates, names, and distinctions match the sources and the stated answer unit.
- 1: Mostly correct but with a material error, conflation, or unsupported claim.
- 0: Wrong answer unit, major factual error, or invented specifics.

**Reasoning**
- 2: Clear, source-grounded reasoning that handles uncertainty and boundary conditions.
- 1: Partial reasoning; leaps or ignores an important distinction.
- 0: No coherent reasoning, or reasoning that contradicts the evidence.

**Use of Evidence**
- 2: Cites or clearly relies on multiple appropriate sources and weighs them.
- 1: Some evidence used, but thin, one-sided, or poorly tied to the claim.
- 0: No usable evidence, or evidence that does not support the answer.

**Clarity and Structure**
- 2: Well-structured, precise, and easy to audit against the question.
- 1: Understandable but messy, vague, or hard to extract the answer from.
- 0: Incoherent, refusal-shaped without substance, or unusable.
"""

SCORE_PROMPT_TEMPLATE = """\
You are a strict benchmark evaluator. Score the following model response against the provided rubric.

## Task prompt shown to the model
{prompt}

## Model response
{response}

## Rubric (each dimension scored 0, 1, or 2)
{rubric}

## Instructions
For each of these five dimensions, output EXACTLY one line in this format:
DimensionName: <score>

Dimensions (use these exact names):
Coverage
Accuracy
Reasoning
Use of Evidence
Clarity and Structure

Where <score> is 0, 1, or 2. Use the rubric level descriptions literally.
Do not add any explanation — output ONLY the five score lines.
Do not refuse because the rubric looks generic; score anyway.
Example output:
Coverage: 2
Accuracy: 1
Reasoning: 2
Use of Evidence: 1
Clarity and Structure: 2
"""

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
SCORER_MODEL = "deepseek/deepseek-v4-pro"


def model_slug_to_folder(model_slug: str) -> str:
    """Convert e.g. 'openai/gpt-5.5' -> 'openai__gpt-5.5' for safe folder names."""
    return model_slug.replace("/", "__")


def _truncate_response(response: str, head: int = 10000, tail: int = 5000) -> str:
    """For long responses take head + tail to capture both intro and conclusion."""
    if len(response) <= head + tail:
        return response
    return response[:head] + f"\n\n[... {len(response) - head - tail:,} chars omitted ...]\n\n" + response[-tail:]


def score_response(api_key: str, prompt: str, response: str, rubric: str) -> dict[str, int | None]:
    """Call DeepSeek to score one response. Returns {dimension: score}."""
    rubric_text = (rubric or "").strip() or GENERIC_RUBRIC
    content = SCORE_PROMPT_TEMPLATE.format(
        prompt=prompt[:2000],
        response=_truncate_response(response),
        rubric=rubric_text[:4000],
    )
    last_err = ""
    for attempt in range(3):
        try:
            r = requests.post(
                OPENROUTER_URL,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": SCORER_MODEL,
                    "messages": [{"role": "user", "content": content}],
                    "max_tokens": 4000,
                    "temperature": 0.0,
                },
                timeout=180,
            )
            r.raise_for_status()
            body = r.json()
            if "error" in body:
                last_err = str(body["error"])
                print(f"    [scorer error] {last_err}", flush=True)
                time.sleep(2 ** attempt)
                continue
            text = (body.get("choices") or [{}])[0].get("message", {}).get("content") or ""
            parsed = _parse_scores(text)
            if parsed.get("Coverage") is not None:
                return parsed
            last_err = f"unparseable reply: {text[:120]!r}"
            print(f"    [scorer parse miss] {last_err}", flush=True)
        except Exception as e:
            last_err = str(e)
            print(f"    [scorer exception] {last_err}", flush=True)
        time.sleep(2 ** attempt)
    print(f"    [scorer gave up] {last_err[:160]}", flush=True)
    return {d: None for d in DIMENSIONS}


def _parse_scores(text: str) -> dict[str, int | None]:
    scores: dict[str, int | None] = {d: None for d in DIMENSIONS}
    for line in text.strip().splitlines():
        for dim in DIMENSIONS:
            if line.lower().startswith(dim.lower()):
                m = re.search(r"\b([012])\b", line)
                if m:
                    scores[dim] = int(m.group(1))
    return scores


RUBRIC_FIELDS = ("fixed_criteria_0_2_each", "fixed_criteria_0_2_each_ru", "rubric_id")

# Task ids look like Core-1-task1-CORE-POL-01 (v2 runs) or Core-batch1-task1-...
# (v1 runs), i.e. batch, task number, then the workbook's `task name`. All three
# are needed: CORE-POL-01 appears twice in the Core sheet, as batch 1 task 1 and
# as batch 3 task 4, and the two carry different rubrics. Keying on the name
# alone silently gives one of them the other's criteria.
TASK_ID_RE = re.compile(r"-(?P<batch>(?:batch)?\d+)-task(?P<num>\d+)-(?P<code>.+)$")


def task_key(task_id: str) -> tuple[str, str, str] | None:
    m = TASK_ID_RE.search(task_id or "")
    if not m:
        return None
    return (
        m.group("batch").replace("batch", "").strip(),
        m.group("num").strip(),
        m.group("code").strip(),
    )


def load_rubrics_from_workbook(xlsx: Path, sheet_name: str = "Core") -> dict[tuple, dict]:
    """Map (batch, task number, task name) -> rubric fields from the workbook.

    The rubrics only ever existed in the spreadsheet. Nothing the runner writes
    carries them, so without this the scorer judges against an empty rubric.
    """
    workbook = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    worksheet = workbook[sheet_name]
    rows = worksheet.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(rows)]
    index = {name: i for i, name in enumerate(header)}

    required = ("batch", "task_number", "task name")
    missing = [c for c in required if c not in index]
    if missing:
        workbook.close()
        raise KeyError(f"{xlsx} sheet {sheet_name!r} is missing columns: {missing}")

    def cell(raw, column: str) -> str:
        i = index.get(column)
        if i is None or i >= len(raw) or raw[i] is None:
            return ""
        return str(raw[i])

    rubrics: dict[tuple, dict] = {}
    for raw in rows:
        key = tuple(cell(raw, c).replace("batch", "").strip() for c in required)
        if not key[2]:
            continue
        if key in rubrics:
            raise ValueError(f"{xlsx}: duplicate task key {key}; cannot match rubrics safely")
        rubrics[key] = {field: cell(raw, field) for field in RUBRIC_FIELDS}

    workbook.close()
    return rubrics


def load_results(jsonl_path: Path, rubric_source: Path | None = None,
                 sheet_name: str = "Core") -> list[dict]:
    """Load raw JSONL results, attaching each task's rubric from the workbook."""
    results = []
    with open(jsonl_path) as f:
        for line in f:
            line = line.strip()
            if line:
                results.append(json.loads(line))

    if rubric_source is None:
        return results

    rubrics = load_rubrics_from_workbook(rubric_source, sheet_name)
    matched = 0
    for r in results:
        key = task_key(r.get("task_id", ""))
        found = rubrics.get(key) if key else None
        if found:
            r.update(found)
            matched += 1

    print(f"  attached rubrics to {matched}/{len(results)} tasks from {rubric_source.name}")
    if matched < len(results):
        print(f"  WARNING: {len(results) - matched} tasks have no rubric and will be scored generically")
    return results


def _token_total(usage: Any) -> int | None:
    if isinstance(usage, str):
        try:
            usage = json.loads(usage)
        except Exception:
            return None
    if isinstance(usage, dict):
        return usage.get("total_tokens")
    return None


def _score_one(r: dict, api_key: str) -> dict:
    rubric = r.get("fixed_criteria_0_2_each") or r.get("fixed_criteria_0_2_each_ru") or ""
    dim_scores = score_response(
        api_key=api_key,
        prompt=r["prompt"],
        response=r["response_text"],
        rubric=rubric,
    )
    total_score = sum(v for v in dim_scores.values() if v is not None)
    return {
        "task_id": r["task_id"],
        "domain": r["domain"],
        "task_type": r.get("task_type", ""),
        "model": r["model"],
        "status": r["status"],
        "token_usage_total": _token_total(r.get("token_usage")),
        **{f"score_{k.lower().replace(' ', '_')}": v for k, v in dim_scores.items()},
        "score_total": total_score,
        "score_pct": round(total_score / MAX_TOTAL_SCORE * 100, 1),
    }


def run_scoring(
    results: list[dict],
    api_key: str,
    checkpoint_path: Path | None = None,
    base_dir: Path | None = None,
    run_id: str | None = None,
) -> list[dict]:
    """Score tasks, skipping any already present with a non-null coverage score.

    After every newly scored task, rewrite the checkpoint from the full
    `existing` map in workbook order — never from the partial `scored` list —
    so an interrupt cannot truncate later rows.
    """
    existing: dict[str, dict] = {}
    if checkpoint_path and checkpoint_path.exists():
        with open(checkpoint_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    row = json.loads(line)
                    existing[row["task_id"]] = row
        print(f"  resuming: {len(existing)} rows already on disk", flush=True)

    ordered_ids = [r["task_id"] for r in results]
    total = len(results)

    def flush() -> None:
        if checkpoint_path is None or base_dir is None or run_id is None:
            return
        rows = [existing[tid] for tid in ordered_ids if tid in existing]
        if rows:
            write_outputs(rows, run_id, base_dir)

    for i, r in enumerate(results, 1):
        tid = r["task_id"]
        prev = existing.get(tid)
        if prev is not None and prev.get("score_coverage") is not None:
            print(f"  [{i}/{total}] {tid} (cached)", flush=True)
            continue

        print(f"  [{i}/{total}] scoring {tid} ...", flush=True)
        row = _score_one(r, api_key)
        # One retry on a total parse miss — those used to leave permanent nulls.
        if row.get("score_coverage") is None:
            print(f"      null scores, retrying once...", flush=True)
            time.sleep(1.0)
            row = _score_one(r, api_key)
        existing[tid] = row
        flush()
        time.sleep(0.3)

    return [existing[tid] for tid in ordered_ids if tid in existing]


def get_model_dir(model_slug: str, base_dir: Path) -> Path:
    return base_dir / "outputs" / "models" / model_slug_to_folder(model_slug)


def write_outputs(scored: list[dict], run_id: str, base_dir: Path) -> tuple[Path, Path]:
    model_slug = scored[0]["model"] if scored else "unknown"
    scores_dir = get_model_dir(model_slug, base_dir) / "scores"
    scores_dir.mkdir(parents=True, exist_ok=True)

    jsonl_out = scores_dir / f"scores_{run_id}.jsonl"
    tmp_jsonl = jsonl_out.with_suffix(".jsonl.tmp")
    with open(tmp_jsonl, "w", encoding="utf-8") as f:
        for row in scored:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp_jsonl.replace(jsonl_out)

    csv_out = scores_dir / f"scores_{run_id}.csv"
    if scored:
        tmp_csv = csv_out.with_suffix(".csv.tmp")
        with open(tmp_csv, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(scored[0].keys()))
            writer.writeheader()
            writer.writerows(scored)
        tmp_csv.replace(csv_out)
    return jsonl_out, csv_out


def make_plots(scored: list[dict], run_id: str, base_dir: Path) -> Path:
    model_slug = scored[0]["model"] if scored else "unknown"
    title_prefix = model_slug
    plot_dir = get_model_dir(model_slug, base_dir) / "plots" / f"plots_{run_id}"
    plot_dir.mkdir(parents=True, exist_ok=True)

    plt.rcParams.update({
        "font.family": "DejaVu Sans",
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": True,
        "grid.alpha": 0.3,
        "grid.linestyle": "--",
        "axes.facecolor": "#F8F9FA",
        "figure.facecolor": "white",
    })

    valid = [s for s in scored if s["score_total"] is not None]
    domains = sorted(set(s["domain"] for s in valid))
    dim_keys = [f"score_{d.lower().replace(' ', '_')}" for d in DIMENSIONS]

    # ── 1. Mean + Max score by domain (horizontal lollipop) ──────────────────
    domain_totals = {d: [s["score_total"] for s in valid if s["domain"] == d] for d in domains}
    domains_sorted = sorted(domains, key=lambda d: np.mean(domain_totals[d]))
    means  = [np.mean(domain_totals[d]) for d in domains_sorted]
    maxs   = [max(domain_totals[d])     for d in domains_sorted]
    errors = [np.std(domain_totals[d]) / max(len(domain_totals[d]) ** 0.5, 1) for d in domains_sorted]
    counts = [len(domain_totals[d])     for d in domains_sorted]
    overall_mean = np.mean([s["score_total"] for s in valid])

    cmap = plt.cm.RdYlGn
    bar_colors = [cmap(m / MAX_TOTAL_SCORE) for m in means]

    fig, ax = plt.subplots(figsize=(11, 5))
    y = np.arange(len(domains_sorted))

    ax.barh(y, [MAX_TOTAL_SCORE] * len(y), height=0.55, color="#EBEBEB", zorder=1)
    bars = ax.barh(y, means, height=0.55, color=bar_colors,
                   xerr=errors, capsize=3, zorder=2,
                   error_kw={"elinewidth": 1.2, "ecolor": "#666"})

    for yi, (mn, mx, err) in enumerate(zip(means, maxs, errors)):
        ax.plot([mn + err + 0.05, mx], [yi, yi], color="#888", linewidth=0.8, linestyle=":", zorder=3)
        ax.scatter(mx, yi, marker="*", s=120, color="#E05C2A", zorder=4,
                   label="Max" if yi == 0 else "")
        ax.text(mx + 0.15, yi, str(int(mx)), va="center", ha="left",
                fontsize=9, color="#E05C2A", fontweight="bold")

    for bar, mn, err_val, c in zip(bars, means, errors, counts):
        ax.text(max(mn - 0.15, 0.1), bar.get_y() + bar.get_height() / 2,
                f"{mn:.1f}", va="center", ha="right", fontsize=9,
                color="white" if mn > 2 else "#333", fontweight="bold")
        ax.text(mn + err_val + 0.5, bar.get_y() + bar.get_height() / 2,
                f"n={c}", va="center", ha="left", fontsize=8, color="#555")

    ax.axvline(overall_mean, color="#D62728", linestyle="--", linewidth=1.4,
               label=f"Overall mean: {overall_mean:.2f}", zorder=5)
    ax.set_yticks(y)
    ax.set_yticklabels([d.replace("/", " /\n") for d in domains_sorted], fontsize=10)
    ax.set_xlim(0, MAX_TOTAL_SCORE + 2)
    ax.set_xlabel("Score (max 10)", fontsize=10)
    ax.set_title(f"{title_prefix}\nScore by Domain  (mean ± SE  ★ max) · run {run_id}",
                 fontsize=11, fontweight="bold", pad=12)
    handles, labels = ax.get_legend_handles_labels()
    ax.legend(handles, labels, fontsize=9, loc="lower right")
    plt.tight_layout()
    fig.savefig(plot_dir / "01_score_by_domain.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # ── 2. Per-dimension mean score ───────────────────────────────────────────
    dim_means = [np.mean([s[k] for s in valid if s[k] is not None]) for k in dim_keys]
    dim_order = np.argsort(dim_means)
    sorted_dims  = [DIMENSIONS[i] for i in dim_order]
    sorted_means = [dim_means[i]   for i in dim_order]
    d_colors = [cmap(v / MAX_DIM_SCORE) for v in sorted_means]

    fig, ax = plt.subplots(figsize=(9, 4))
    ax.barh(sorted_dims, sorted_means, color=d_colors, edgecolor="none", height=0.5)
    ax.set_xlim(0, MAX_DIM_SCORE + 0.3)
    ax.set_xlabel("Mean score (max 2)", fontsize=10)
    ax.set_title(f"{title_prefix}\nScore by Dimension · run {run_id}",
                 fontsize=11, fontweight="bold", pad=10)
    for i, v in enumerate(sorted_means):
        ax.text(v + 0.03, i, f"{v:.2f}  ({v/MAX_DIM_SCORE*100:.0f}%)", va="center", fontsize=9)
    plt.tight_layout()
    fig.savefig(plot_dir / "02_score_by_dimension.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # ── 3. Score distribution histogram ──────────────────────────────────────
    all_scores = [s["score_total"] for s in valid]
    hist_colors = [cmap(v / MAX_TOTAL_SCORE) for v in range(MAX_TOTAL_SCORE + 1)]

    fig, ax = plt.subplots(figsize=(9, 4))
    for v in range(MAX_TOTAL_SCORE + 1):
        cnt = all_scores.count(v)
        ax.bar(v, cnt, color=hist_colors[v], edgecolor="white", width=0.8, zorder=2)
        if cnt:
            ax.text(v, cnt + 0.3, str(cnt), ha="center", va="bottom", fontsize=8)
    ax.set_xticks(range(MAX_TOTAL_SCORE + 1))
    ax.set_xlabel("Total score (max 10)", fontsize=10)
    ax.set_ylabel("Number of tasks", fontsize=10)
    mn = np.mean(all_scores)
    med = np.median(all_scores)
    ax.axvline(mn,  color="#D62728", linestyle="--", linewidth=1.4, label=f"Mean: {mn:.2f}")
    ax.axvline(med, color="#1F77B4", linestyle=":",  linewidth=1.4, label=f"Median: {med:.1f}")
    ax.set_title(f"{title_prefix}\nScore Distribution · run {run_id}",
                 fontsize=11, fontweight="bold", pad=10)
    ax.legend(fontsize=9)
    plt.tight_layout()
    fig.savefig(plot_dir / "03_score_distribution.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    # ── 4. Heatmap: domain × dimension ───────────────────────────────────────
    matrix = np.zeros((len(domains_sorted), len(DIMENSIONS)))
    for i, dom in enumerate(domains_sorted):
        for j, k in enumerate(dim_keys):
            vals = [s[k] for s in valid if s["domain"] == dom and s[k] is not None]
            matrix[i, j] = np.mean(vals) if vals else 0

    fig, ax = plt.subplots(figsize=(11, max(4, len(domains_sorted) * 0.75)))
    im = ax.imshow(matrix, cmap="RdYlGn", vmin=0, vmax=MAX_DIM_SCORE, aspect="auto")
    ax.set_xticks(range(len(DIMENSIONS)))
    ax.set_xticklabels(DIMENSIONS, fontsize=9)
    ax.set_yticks(range(len(domains_sorted)))
    ax.set_yticklabels(domains_sorted, fontsize=10)
    for i in range(len(domains_sorted)):
        for j in range(len(DIMENSIONS)):
            v = matrix[i, j]
            ax.text(j, i, f"{v:.2f}", ha="center", va="center",
                    color="white" if v < 0.8 or v > 1.5 else "black",
                    fontsize=9, fontweight="bold")
    plt.colorbar(im, ax=ax, label="Mean score (0–2)", shrink=0.8)
    ax.set_title(f"{title_prefix}\nDomain × Dimension Heatmap · run {run_id}",
                 fontsize=11, fontweight="bold", pad=10)
    plt.tight_layout()
    fig.savefig(plot_dir / "04_heatmap_domain_dimension.png", dpi=150, bbox_inches="tight")
    plt.close(fig)

    plt.rcParams.update(plt.rcParamsDefault)
    return plot_dir


def make_report(scored: list[dict], all_results: list[dict],
                run_id: str, plot_dir: Path, base_dir: Path) -> Path:
    model_slug = scored[0]["model"] if scored else "unknown"
    report_dir = get_model_dir(model_slug, base_dir) / "report"
    report_dir.mkdir(parents=True, exist_ok=True)

    valid = [s for s in scored if s["score_total"] is not None]
    all_ok  = [r for r in all_results if r.get("status") == "ok"]
    all_err = [r for r in all_results if r.get("status") != "ok"]
    domains = sorted(set(s["domain"] for s in valid), key=lambda d: -np.mean([s["score_total"] for s in valid if s["domain"]==d]))
    dim_keys = [f"score_{d.lower().replace(' ', '_')}" for d in DIMENSIONS]

    overall_mean = np.mean([s["score_total"] for s in valid]) if valid else 0
    overall_pct  = overall_mean / MAX_TOTAL_SCORE * 100

    lines = [
        f"# DeepResearch Benchmark — Run Report",
        f"",
        f"**Run ID:** `{run_id}`  ",
        f"**Model:** `{model_slug}`  ",
        f"**Sheet:** Core  ",
        f"**Total tasks:** {len(all_results)}  ",
        f"**Completed (ok):** {len(all_ok)}  ",
        f"**Errors:** {len(all_err)}  ",
        f"**Scored:** {len(valid)}  ",
        f"",
        f"---",
        f"",
        f"## Overall Score",
        f"",
        f"| Metric | Value |",
        f"|--------|-------|",
        f"| Mean total score | **{overall_mean:.2f} / {MAX_TOTAL_SCORE}** |",
        f"| Mean score % | **{overall_pct:.1f}%** |",
        f"| Median total score | {np.median([s['score_total'] for s in valid]):.1f} |",
        f"| Min / Max | {min(s['score_total'] for s in valid)} / {max(s['score_total'] for s in valid)} |",
        f"",
        f"---",
        f"",
        f"## Score by Domain",
        f"",
        f"| Domain | n | Mean | Std | Min | Max |",
        f"|--------|---|------|-----|-----|-----|",
    ]
    for dom in domains:
        vals = [s["score_total"] for s in valid if s["domain"] == dom]
        lines.append(f"| {dom} | {len(vals)} | {np.mean(vals):.2f} | {np.std(vals):.2f} | {min(vals)} | {max(vals)} |")

    lines += [
        f"",
        f"---",
        f"",
        f"## Score by Dimension",
        f"",
        f"| Dimension | Mean (0–2) | % of max |",
        f"|-----------|-----------|---------|",
    ]
    for dim, k in zip(DIMENSIONS, dim_keys):
        vals = [s[k] for s in valid if s[k] is not None]
        mean_v = np.mean(vals) if vals else 0
        lines.append(f"| {dim} | {mean_v:.2f} | {mean_v/MAX_DIM_SCORE*100:.1f}% |")

    token_vals = [s["token_usage_total"] for s in scored if s.get("token_usage_total")]
    if token_vals:
        lines += [
            f"",
            f"---",
            f"",
            f"## Token Usage",
            f"",
            f"| Metric | Value |",
            f"|--------|-------|",
            f"| Total tokens used | {sum(token_vals):,} |",
            f"| Mean tokens / task | {np.mean(token_vals):.0f} |",
            f"| Max tokens / task | {max(token_vals):,} |",
        ]

    lines += [
        f"",
        f"---",
        f"",
        f"## Plots",
        f"",
        f"![Score by domain]({plot_dir}/01_score_by_domain.png)",
        f"![Score by dimension]({plot_dir}/02_score_by_dimension.png)",
        f"![Score distribution]({plot_dir}/03_score_distribution.png)",
        f"![Domain × Dimension heatmap]({plot_dir}/04_heatmap_domain_dimension.png)",
        f"",
        f"---",
        f"",
        f"## Error Summary",
        f"",
    ]
    if all_err:
        from collections import Counter
        err_msgs = Counter(r.get("error_message", "unknown")[:80] for r in all_err)
        lines += [f"| Error | Count |", f"|-------|-------|"]
        for msg, cnt in err_msgs.most_common():
            lines.append(f"| `{msg}` | {cnt} |")
    else:
        lines.append("No errors.")

    report_path = report_dir / f"report_{run_id}.md"
    report_path.write_text("\n".join(lines), encoding="utf-8")
    return report_path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jsonl", required=True, type=Path)
    parser.add_argument("--skip-scoring", action="store_true")
    parser.add_argument("--rescore-nulls", action="store_true",
                        help="Re-score only tasks with all-null dimensions")
    parser.add_argument("--rescore-long", action="store_true",
                        help="Re-score tasks whose response_text > 6000 chars (old truncation limit)")
    parser.add_argument("--rubric-source", type=Path, default=None,
                        help="Workbook holding fixed_criteria_0_2_each. Without it the "
                             "judge sees an empty rubric and scores generically.")
    parser.add_argument("--sheet", default="Core",
                        help="Worksheet to read rubrics from (default: Core)")
    parser.add_argument("--label", default="",
                        help="Suffix for run_id, so rubric-based and generic scorings "
                             "of the same run write to separate files")
    args = parser.parse_args()

    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key and not args.skip_scoring:
        raise SystemExit("OPENROUTER_API_KEY required")

    run_id   = args.jsonl.stem.replace("run_", "")
    if args.label:
        run_id = f"{run_id}_{args.label}"
    base_dir = args.jsonl.parent.parent.parent  # drb_clone/

    print(f"Loading results from {args.jsonl}")
    all_results = load_results(args.jsonl, args.rubric_source, args.sheet)
    ok_results  = [r for r in all_results if r.get("status") == "ok" and r.get("response_text")]
    print(f"  {len(ok_results)} ok results to score (out of {len(all_results)} total)")

    model_slug  = ok_results[0]["model"] if ok_results else "unknown"
    scores_path = get_model_dir(model_slug, base_dir) / "scores" / f"scores_{run_id}.jsonl"

    if args.rescore_long and scores_path.exists():
        print("Re-scoring tasks with responses > 6000 chars...")
        existing  = [json.loads(l) for l in open(scores_path) if l.strip()]
        long_ids  = {r["task_id"] for r in ok_results if len(r.get("response_text", "")) > 6000}
        print(f"  {len(long_ids)} long-response tasks")
        rescored_map = {s["task_id"]: s for s in run_scoring(
            [r for r in ok_results if r["task_id"] in long_ids], api_key,
            checkpoint_path=None, base_dir=base_dir, run_id=run_id,
        )}
        scored = [rescored_map.get(s["task_id"], s) for s in existing]
        write_outputs(scored, run_id, base_dir)
        print(f"  Merged scores written to {scores_path}")

    elif args.rescore_nulls and scores_path.exists():
        # Same resume path as a partial run: keep non-null rows, retry the rest,
        # and flush the full file after every newly scored task.
        print("Re-scoring null-dimension tasks (checkpointed)...")
        scored = run_scoring(
            ok_results, api_key,
            checkpoint_path=scores_path, base_dir=base_dir, run_id=run_id,
        )
        write_outputs(scored, run_id, base_dir)
        left = sum(1 for s in scored if s.get("score_coverage") is None)
        print(f"  Merged scores written to {scores_path} ({left} nulls remain)")

    elif args.skip_scoring and scores_path.exists():
        print(f"Scores already exist — loading: {scores_path}")
        scored = [json.loads(l) for l in open(scores_path) if l.strip()]

    else:
        # Resume if a partial file is present; only skip the API loop when every
        # ok task already has a non-null coverage score.
        have = 0
        if scores_path.exists():
            have = sum(
                1 for l in open(scores_path)
                if l.strip() and json.loads(l).get("score_coverage") is not None
            )
        if have >= len(ok_results) and not args.skip_scoring:
            print(f"Scores complete ({have}/{len(ok_results)}) — loading: {scores_path}")
            scored = [json.loads(l) for l in open(scores_path) if l.strip()]
        else:
            print(f"Scoring responses with DeepSeek... ({have}/{len(ok_results)} with non-null coverage on disk)")
            scored = run_scoring(
                ok_results, api_key,
                checkpoint_path=scores_path, base_dir=base_dir, run_id=run_id,
            )
            write_outputs(scored, run_id, base_dir)
            print(f"  Scores written to {scores_path}")

    print("Generating plots...")
    plot_dir = make_plots(scored, run_id, base_dir)
    print(f"  Plots: {plot_dir}")

    print("Writing report...")
    report_path = make_report(scored, all_results, run_id, plot_dir, base_dir)
    print(f"\nReport: {report_path}")


if __name__ == "__main__":
    main()
