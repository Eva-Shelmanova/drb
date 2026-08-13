"""Compute every number quoted in the Results section for all evaluated models.

Prints overall generic/rubric means, per-domain and per-dimension rubric means,
paired generic-vs-rubric Wilcoxon tests, and selected between-model tests.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np

V2 = Path(__file__).resolve().parent / ".." / ".." / "benchmark_test_v2"

MODELS = [
    ("Sonar Pro", "perplexity__sonar-pro-search"),
    ("Inkling", "thinkingmachines__inkling"),
    ("Qwen3.7 Max", "qwen__qwen3.7-max"),
    ("Gemini 3.1 Pro", "google__gemini-3.1-pro-preview"),
    ("LongCat 2.0", "meituan__longcat-2.0"),
    ("GLM 5.2", "z-ai__glm-5.2"),
    ("GPT-5.5", "openai__gpt-5.5"),
    ("DeepSeek V4 Pro", "deepseek__deepseek-v4-pro"),
    ("DeepSeek V4 Flash", "deepseek__deepseek-v4-flash-0731"),
    ("Kimi K2.6", "moonshotai__kimi-k2.6"),
    ("Claude Opus 4.8", "anthropic__claude-opus-4.8"),
    ("MiniMax M3", "minimax__minimax-m3"),
]

DIM_KEYS = [
    ("score_coverage", "Coverage"),
    ("score_accuracy", "Accuracy"),
    ("score_reasoning", "Reasoning"),
    ("score_use_of_evidence", "Use of Evidence"),
    ("score_clarity_and_structure", "Clarity \\& Structure"),
]

DOMAINS = [
    ("policy/governance", "policy/gov"),
    ("economics", "economics"),
    ("technology", "technology"),
    ("general", "general"),
    ("science", "science"),
    ("environment", "environment"),
    ("health", "health"),
]


def latest(folder: str, mode: str) -> Path | None:
    d = V2 / "outputs" / "models" / folder / "scores"
    files = list(d.glob(f"scores_*_{mode}.jsonl"))
    if not files:
        return None
    return sorted(files, key=os.path.getmtime)[-1]


def load(path: Path) -> dict[str, dict]:
    rows = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                r = json.loads(line)
                rows[r["task_id"]] = r
    return rows


def wilcoxon_signed_rank(diffs: list[float]) -> tuple[float, int]:
    """Two-sided normal approximation with tie correction; zero diffs dropped."""
    d = np.asarray([x for x in diffs if x != 0], dtype=float)
    n = len(d)
    if n < 5:
        return float("nan"), n

    order = np.argsort(np.abs(d))
    absd = np.abs(d)[order]
    ranks = np.empty(n, dtype=float)
    i = 0
    tie_term = 0.0
    while i < n:
        j = i
        while j + 1 < n and absd[j + 1] == absd[i]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        ranks[i : j + 1] = avg
        t = j - i + 1
        if t > 1:
            tie_term += t**3 - t
        i = j + 1

    signs = np.sign(d)[order]
    w_plus = float(ranks[signs > 0].sum())
    mean_w = n * (n + 1) / 4.0
    var_w = n * (n + 1) * (2 * n + 1) / 24.0 - tie_term / 48.0
    if var_w <= 0:
        return float("nan"), n
    z = (w_plus - mean_w) / math.sqrt(var_w)
    p = math.erfc(abs(z) / math.sqrt(2))
    return p, n


def fmt_p(p: float) -> str:
    if math.isnan(p):
        return "n/a"
    if p < 1e-10:
        return "<1e-10"
    return f"{p:.2e}"


def main() -> None:
    generic, rubric = {}, {}
    for name, folder in MODELS:
        g, r = latest(folder, "generic"), latest(folder, "rubric")
        if g is None or r is None:
            print(f"MISSING {name}: generic={g} rubric={r}")
            continue
        generic[name] = load(g)
        rubric[name] = load(r)

    names = [n for n, _ in MODELS if n in rubric]

    print("\n=== TABLE I: overall means, perfect-10 rates, paired Wilcoxon ===")
    print(f"{'Model':<20}{'Generic':>9}{'Rubric':>9}{'Delta':>8}{'p10 gen':>9}{'p10 rub':>9}{'p':>12}")
    for n in names:
        common = sorted(set(generic[n]) & set(rubric[n]))
        gv = [generic[n][t]["score_total"] for t in common if generic[n][t].get("score_total") is not None]
        rv = [rubric[n][t]["score_total"] for t in common if rubric[n][t].get("score_total") is not None]
        diffs = [
            generic[n][t]["score_total"] - rubric[n][t]["score_total"]
            for t in common
            if generic[n][t].get("score_total") is not None and rubric[n][t].get("score_total") is not None
        ]
        p, _ = wilcoxon_signed_rank(diffs)
        p10g = 100.0 * sum(1 for v in gv if v == 10) / max(len(gv), 1)
        p10r = 100.0 * sum(1 for v in rv if v == 10) / max(len(rv), 1)
        print(
            f"{n:<20}{np.mean(gv):>9.2f}{np.mean(rv):>9.2f}"
            f"{np.mean(gv) - np.mean(rv):>8.2f}{p10g:>8.1f}%{p10r:>8.1f}%{fmt_p(p):>12}"
        )

    print("\n=== TABLE II: rubric mean total by domain ===")
    header = f"{'Domain':<16}" + "".join(f"{n[:9]:>10}" for n in names)
    print(header)
    for dom, label in DOMAINS:
        cells = []
        for n in names:
            vals = [r["score_total"] for r in rubric[n].values() if r.get("domain") == dom and r.get("score_total") is not None]
            cells.append(np.mean(vals) if vals else float("nan"))
        n_dom = sum(1 for r in rubric[names[0]].values() if r.get("domain") == dom)
        print(f"{label + f' ({n_dom})':<16}" + "".join(f"{c:>10.2f}" for c in cells))

    print("\n=== TABLE III: rubric dimension means (0-2) ===")
    print(f"{'Dimension':<22}" + "".join(f"{n[:9]:>10}" for n in names))
    for key, label in DIM_KEYS:
        cells = []
        for n in names:
            vals = [r[key] for r in rubric[n].values() if r.get(key) is not None]
            cells.append(np.mean(vals) if vals else float("nan"))
        print(f"{label:<22}" + "".join(f"{c:>10.2f}" for c in cells))

    print("\n=== Selected between-model paired tests (rubric totals) ===")
    pairs = [
        ("Sonar Pro", "Inkling"),
        ("Inkling", "Qwen3.7 Max"),
        ("Qwen3.7 Max", "Gemini 3.1 Pro"),
        ("Gemini 3.1 Pro", "LongCat 2.0"),
        ("GPT-5.5", "DeepSeek V4 Pro"),
        ("DeepSeek V4 Pro", "DeepSeek V4 Flash"),
        ("Claude Opus 4.8", "MiniMax M3"),
    ]
    for a, b in pairs:
        if a not in rubric or b not in rubric:
            continue
        common = sorted(set(rubric[a]) & set(rubric[b]))
        diffs = [
            rubric[a][t]["score_total"] - rubric[b][t]["score_total"]
            for t in common
            if rubric[a][t].get("score_total") is not None and rubric[b][t].get("score_total") is not None
        ]
        p, n = wilcoxon_signed_rank(diffs)
        print(f"{a:<18} vs {b:<18} mean diff={np.mean(diffs):+.2f}  n={n:>3}  p={fmt_p(p)}")

    print("\n=== Judge-gap summary ===")
    gaps = []
    for n in names:
        common = sorted(set(generic[n]) & set(rubric[n]))
        gv = [generic[n][t]["score_total"] for t in common if generic[n][t].get("score_total") is not None]
        rv = [rubric[n][t]["score_total"] for t in common if rubric[n][t].get("score_total") is not None]
        gaps.append((n, np.mean(gv) - np.mean(rv)))
    gaps.sort(key=lambda t: t[1])
    print(f"smallest gap: {gaps[0][0]} {gaps[0][1]:.2f}   largest gap: {gaps[-1][0]} {gaps[-1][1]:.2f}")
    print(f"mean gap across models: {np.mean([g for _, g in gaps]):.2f}")

    print("\n=== Accuracy penalty (generic minus rubric, per dimension, mean over models) ===")
    for key, label in DIM_KEYS:
        deltas = []
        for n in names:
            common = sorted(set(generic[n]) & set(rubric[n]))
            g = [generic[n][t][key] for t in common if generic[n][t].get(key) is not None]
            r = [rubric[n][t][key] for t in common if rubric[n][t].get(key) is not None]
            if g and r:
                deltas.append(np.mean(g) - np.mean(r))
        print(f"{label:<22}{np.mean(deltas):>8.2f}")


if __name__ == "__main__":
    main()
