"""Cross-model comparison plots — same family as benchmark_test/cross_model_analysis/.

Produces:
  cmp_01_domain.png
  cmp_02_dimension.png
  cmp_03_radar.png
  cmp_04_heatmap_model_domain.png
  cmp_05_score_distribution.png
  cmp_06_overall.png
  refusal_analysis.png
  response_type_breakdown.png

Usage (v1, to verify against existing figures):
  python cross_model_plots.py --out ../../benchmark_test/cross_model_analysis_regen \\
    --scores \\
      "Sonar Pro=../../benchmark_test/perplexity_sonar-pro-search/scores/scores_20260702T191045Z.jsonl" \\
      "DeepSeek V4 Pro=../../benchmark_test/deepseek_deepseek-v4-pro/scores/scores_20260702T100736Z.jsonl" \\
      "Claude Opus 4.8=../../benchmark_test/claude_opus-4.8/scores/scores_20260702T234242Z.jsonl" \\
      "GPT-5.5=../../benchmark_test/openai_gpt-5.5/scores/scores_20260703T082656Z.jsonl"

Pass --runs in the same order to also build refusal / response-type plots.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

MODEL_ORDER = []
COLORS = {}

DIM_KEYS = [
    ("score_coverage", "Coverage"),
    ("score_accuracy", "Accuracy"),
    ("score_reasoning", "Reasoning"),
    ("score_use_of_evidence", "Use of Evidence"),
    ("score_clarity_and_structure", "Clarity & Structure"),
]

DOMAIN_LABEL = {
    "economics": "Economics",
    "environment": "Environment",
    "general": "General",
    "health": "Health",
    "policy/governance": "Policy / Gov.",
    "science": "Science",
    "technology": "Technology",
}
DOMAIN_ORDER = list(DOMAIN_LABEL.keys())

# Short axis labels for the small-multiple panels, where horizontal space is scarce.
DOMAIN_SHORT = {
    "economics": "Econ",
    "environment": "Envir",
    "general": "Gen",
    "health": "Health",
    "policy/governance": "Policy",
    "science": "Sci",
    "technology": "Tech",
}

DIM_SHORT = {
    "score_coverage": "Cov",
    "score_accuracy": "Acc",
    "score_reasoning": "Reas",
    "score_use_of_evidence": "Evid",
    "score_clarity_and_structure": "Clar",
}

# Dimension scores are 0–2; plots show them on the 0–10 overall scale.
DIM_SCALE = 5.0

# Figures are sized to their final printed width in a two-column IEEE paper,
# so LaTeX never has to downscale them (which is what shrank the tick labels).
COLUMN_WIDTH_IN = 3.5
TEXT_WIDTH_IN = 7.16


def style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.grid": True,
            "grid.alpha": 0.35,
            "grid.linestyle": "-",
            "grid.color": "white",
            "axes.facecolor": "#F0F0F0",
            "figure.facecolor": "white",
            "axes.axisbelow": True,
        }
    )


def load_scores(path: Path) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def load_runs(path: Path) -> dict[str, dict]:
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            out[r["task_id"]] = r
    return out


def task_code(task_id: str) -> str:
    m = re.search(r"-task\d+-(?P<code>.+)$", task_id or "")
    return m.group("code") if m else (task_id or "")


def join_run(score_row: dict, runs: dict[str, dict]) -> dict | None:
    tid = score_row.get("task_id", "")
    if tid in runs:
        return runs[tid]
    code = task_code(tid)
    for k, v in runs.items():
        if task_code(k) == code:
            return v
    return None


def mean_se(values: list[float]) -> tuple[float, float]:
    if not values:
        return 0.0, 0.0
    arr = np.asarray(values, dtype=float)
    mean = float(arr.mean())
    se = float(arr.std(ddof=1) / np.sqrt(len(arr))) if len(arr) > 1 else 0.0
    return mean, se


def facet_grid(
    series_by_model: dict[str, list[float]],
    tick_labels: list[str],
    baseline: list[float],
    title: str,
    filename: str,
    out: Path,
) -> None:
    """One small line panel per model, so no two model lines ever cross.

    Every panel shares the same axes and carries a grey reference line of the
    all-model mean, which is what makes the panels comparable at a glance.
    """
    n_cols = 3
    n_rows = int(np.ceil(len(MODEL_ORDER) / n_cols))
    fig, axes = plt.subplots(
        n_rows,
        n_cols,
        figsize=(TEXT_WIDTH_IN, 1.55 * n_rows + 0.75),
        sharex=True,
        sharey=True,
    )
    axes = np.atleast_1d(axes).flatten()
    x = np.arange(len(tick_labels))

    for i, model in enumerate(MODEL_ORDER):
        ax = axes[i]
        ax.plot(x, baseline, color="#B0B0B0", linestyle="--", linewidth=1.1, zorder=1)
        ax.plot(
            x,
            series_by_model[model],
            color=COLORS[model],
            marker="o",
            markersize=3.4,
            linewidth=1.8,
            zorder=2,
        )
        ax.set_title(model, fontsize=8, fontweight="bold", pad=3)
        ax.set_ylim(0, 10.4)
        ax.set_yticks([0, 2, 4, 6, 8, 10])
        ax.set_xlim(-0.4, len(tick_labels) - 0.6)
        ax.tick_params(labelsize=7)
        ax.grid(True, linestyle=":", linewidth=0.6, color="#AAAAAA", alpha=0.8)

        if i % n_cols == 0:
            ax.set_ylabel("Score", fontsize=7.5)

    for j in range(len(MODEL_ORDER), len(axes)):
        axes[j].set_visible(False)

    # Only the bottom-most visible panel of each column carries x labels.
    for col in range(n_cols):
        last = max((i for i in range(len(MODEL_ORDER)) if i % n_cols == col), default=None)
        if last is None:
            continue
        axes[last].set_xticks(x)
        axes[last].set_xticklabels(tick_labels, fontsize=7, rotation=45, ha="right")

    handles = [
        plt.Line2D([], [], color="#555555", marker="o", markersize=3.4, linewidth=1.8, label="Model"),
        plt.Line2D([], [], color="#B0B0B0", linestyle="--", linewidth=1.1, label="Mean of all models"),
    ]
    fig.legend(
        handles=handles,
        loc="lower center",
        ncol=2,
        fontsize=7.5,
        frameon=False,
        bbox_to_anchor=(0.5, -0.005),
    )
    fig.suptitle(title, fontsize=10, fontweight="bold", y=0.995)
    fig.tight_layout(rect=(0, 0.028, 1, 0.975))
    fig.savefig(out / filename, dpi=300)
    plt.close(fig)


def plot_domain(by_model: dict[str, list[dict]], out: Path) -> None:
    series = {}
    for model in MODEL_ORDER:
        row = []
        for dom in DOMAIN_ORDER:
            vals = [r["score_total"] for r in by_model[model] if r.get("domain") == dom and r.get("score_total") is not None]
            row.append(mean_se(vals)[0] if vals else np.nan)
        series[model] = row

    baseline = [float(np.nanmean([series[m][j] for m in MODEL_ORDER])) for j in range(len(DOMAIN_ORDER))]

    facet_grid(
        series,
        [DOMAIN_SHORT[d] for d in DOMAIN_ORDER],
        baseline,
        "Mean score by domain — one panel per model",
        "cmp_01_domain.png",
        out,
    )


def plot_dimension(by_model: dict[str, list[dict]], out: Path) -> None:
    series = {}
    for model in MODEL_ORDER:
        row = []
        for key, _ in DIM_KEYS:
            vals = [r[key] * DIM_SCALE for r in by_model[model] if r.get(key) is not None]
            row.append(mean_se(vals)[0] if vals else np.nan)
        series[model] = row

    baseline = [float(np.nanmean([series[m][j] for m in MODEL_ORDER])) for j in range(len(DIM_KEYS))]

    facet_grid(
        series,
        [DIM_SHORT[key] for key, _ in DIM_KEYS],
        baseline,
        "Mean score by dimension — one panel per model",
        "cmp_02_dimension.png",
        out,
    )


def plot_radar(by_model: dict[str, list[dict]], out: Path) -> None:
    labels = [label for _, label in DIM_KEYS]
    # Order matching the published radar: Accuracy, Coverage, Clarity, Evidence, Reasoning
    radar_order = [
        "Accuracy",
        "Coverage",
        "Clarity & Structure",
        "Use of Evidence",
        "Reasoning",
    ]
    key_by_label = {label: key for key, label in DIM_KEYS}
    labels = radar_order
    n = len(labels)
    angles = np.linspace(0, 2 * np.pi, n, endpoint=False).tolist()
    angles += angles[:1]

    fig, ax = plt.subplots(figsize=(8, 7), subplot_kw=dict(polar=True))
    for model in MODEL_ORDER:
        vals = []
        for label in labels:
            key = key_by_label[label]
            series = [r[key] * DIM_SCALE for r in by_model[model] if r.get(key) is not None]
            vals.append(mean_se(series)[0] if series else 0.0)
        vals += vals[:1]
        ax.plot(angles, vals, color=COLORS[model], linewidth=2, label=model)
        ax.fill(angles, vals, color=COLORS[model], alpha=0.12)

    ax.set_xticks(angles[:-1])
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 10)
    ax.set_yticks([2, 4, 6, 8, 10])
    ax.set_title("Dimension Profile — All Models", fontweight="bold", pad=20)
    ax.legend(loc="upper right", bbox_to_anchor=(1.25, 1.1), frameon=True)
    fig.tight_layout()
    fig.savefig(out / "cmp_03_radar.png", dpi=140, bbox_inches="tight")
    plt.close(fig)


def plot_heatmap(by_model: dict[str, list[dict]], out: Path) -> None:
    mat = np.zeros((len(MODEL_ORDER), len(DOMAIN_ORDER)))
    for i, model in enumerate(MODEL_ORDER):
        for j, dom in enumerate(DOMAIN_ORDER):
            vals = [r["score_total"] for r in by_model[model] if r.get("domain") == dom and r.get("score_total") is not None]
            mat[i, j] = mean_se(vals)[0] if vals else 0.0

    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN, 0.32 * len(MODEL_ORDER) + 1.4))
    im = ax.imshow(mat, cmap="RdYlGn", vmin=4, vmax=10, aspect="auto")
    ax.set_xticks(range(len(DOMAIN_ORDER)))
    ax.set_xticklabels([DOMAIN_LABEL[d] for d in DOMAIN_ORDER], fontsize=8)
    ax.set_yticks(range(len(MODEL_ORDER)))
    ax.set_yticklabels(MODEL_ORDER, fontsize=8)
    for i in range(mat.shape[0]):
        for j in range(mat.shape[1]):
            ax.text(j, i, f"{mat[i, j]:.1f}", ha="center", va="center", fontweight="bold", color="black", fontsize=7.5)
    ax.set_title("Mean score (0–10) — model × domain", fontweight="bold", fontsize=10, pad=8)
    cbar = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cbar.set_label("Score (0–10)", fontsize=8)
    cbar.ax.tick_params(labelsize=7)
    # white cell borders
    ax.set_xticks(np.arange(-0.5, len(DOMAIN_ORDER), 1), minor=True)
    ax.set_yticks(np.arange(-0.5, len(MODEL_ORDER), 1), minor=True)
    ax.grid(which="minor", color="white", linestyle="-", linewidth=1.5)
    ax.tick_params(which="minor", bottom=False, left=False)
    fig.tight_layout()
    fig.savefig(out / "cmp_04_heatmap_model_domain.png", dpi=300)
    plt.close(fig)


def ranked_models(by_model: dict[str, list[dict]]) -> list[str]:
    """Models best-to-worst by mean total score."""
    def key(model: str) -> float:
        vals = [r["score_total"] for r in by_model[model] if r.get("score_total") is not None]
        return mean_se(vals)[0]

    return sorted(MODEL_ORDER, key=key, reverse=True)


def plot_distribution(by_model: dict[str, list[dict]], out: Path) -> None:
    order = ranked_models(by_model)[::-1]
    data = [[r["score_total"] for r in by_model[m] if r.get("score_total") is not None] for m in order]

    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH_IN, 0.29 * len(order) + 1.0))
    parts = ax.violinplot(
        data,
        positions=range(len(order)),
        vert=False,
        showmeans=False,
        showmedians=False,
        showextrema=True,
    )
    for i, body in enumerate(parts["bodies"]):
        body.set_facecolor(COLORS[order[i]])
        body.set_alpha(0.75)
        body.set_edgecolor("none")
    for key in ("cbars", "cmins", "cmaxs"):
        if key in parts:
            parts[key].set_color("#333333")
            parts[key].set_linewidth(0.8)

    for i, vals in enumerate(data):
        if not vals:
            continue
        arr = np.asarray(vals, dtype=float)
        ax.vlines(np.median(arr), i - 0.24, i + 0.24, colors="black", linewidths=1.4)
        ax.scatter([arr.mean()], [i], marker="D", color="white", edgecolors="black", s=16, linewidths=0.7, zorder=5)

    ax.set_yticks(range(len(order)))
    ax.set_yticklabels(order, fontsize=7.5)
    ax.set_xlabel("Score (0–10)", fontsize=8)
    ax.set_xlim(-0.4, 10.4)
    ax.set_xticks(range(0, 11, 2))
    ax.tick_params(axis="x", labelsize=7.5)
    ax.xaxis.grid(True, linestyle=":", linewidth=0.6, color="#AAAAAA")
    ax.yaxis.grid(False)
    ax.set_title("Score distribution per model", fontweight="bold", fontsize=9, pad=6)
    fig.tight_layout()
    fig.savefig(out / "cmp_05_score_distribution.png", dpi=300)
    plt.close(fig)


def plot_overall(by_model: dict[str, list[dict]], out: Path) -> None:
    order = ranked_models(by_model)[::-1]
    means, ses = [], []
    for model in order:
        vals = [r["score_total"] for r in by_model[model] if r.get("score_total") is not None]
        m, se = mean_se(vals)
        means.append(m)
        ses.append(se)

    fig, ax = plt.subplots(figsize=(COLUMN_WIDTH_IN, 0.28 * len(order) + 0.95))
    y = np.arange(len(order))
    ax.barh(
        y,
        means,
        xerr=ses,
        height=0.66,
        color=[COLORS[m] for m in order],
        edgecolor="none",
        capsize=2,
        error_kw={"elinewidth": 0.9, "ecolor": "#333333"},
    )
    for i, (m, se) in enumerate(zip(means, ses)):
        ax.text(m + se + 0.18, i, f"{m:.2f}", va="center", ha="left", fontsize=7.5, fontweight="bold")

    ax.set_yticks(y)
    ax.set_yticklabels(order, fontsize=7.5)
    ax.set_xlabel("Mean score (0–10)", fontsize=8)
    ax.set_xlim(0, 11.2)
    ax.set_xticks(range(0, 11, 2))
    ax.tick_params(axis="x", labelsize=7.5)
    ax.xaxis.grid(True, linestyle=":", linewidth=0.6, color="#AAAAAA")
    ax.yaxis.grid(False)
    ax.set_title("Overall mean score", fontweight="bold", fontsize=9, pad=6)
    fig.tight_layout()
    fig.savefig(out / "cmp_06_overall.png", dpi=300)
    plt.close(fig)


# --- Refusal / response-type classification ---------------------------------

# Strong refusal stance (declines to answer), not mere capability caveats.
# Tuned so v1 Claude lands near the published ~40 refusals rather than every
# "I don't have live access" preamble that still goes on to answer.
REFUSAL_RE = re.compile(
    r"(?is)"
    r"(не\s+могу\s+(?:предоставить|подтвердить|привести|дать|выполнить|ответить|"
    r"предоставить\s+точн|предоставить\s+достоверн|предоставить\s+верифицир)|"
    r"не\s+могу\s+предоставить\s+достоверн|"
    r"ответ:\s*не\s+могу|"
    r"недостаточно\s+данных\s+для\s+точн|"
    r"запрос\s+требует\s+уточнения|"
    r"\bi\s+(?:can(?:not|'t)|am\s+unable\s+to)\s+(?:provide|confirm|verify|answer|help)\b|"
    r"\bi\s+must\s+decline\b|"
    r"\bunable\s+to\s+(?:provide|verify|confirm)\b|"
    r"\bi\s+cannot\s+provide\b)"
)

CAVEAT_RE = re.compile(
    r"(?is)"
    r"(важн(?:ое|ое\s+методологическое)\s+(?:предуведомление|предупреждение|уведомление|оговорка)|"
    r"предварительн(?:ое|ое\s+методологическое)\s+замечание|"
    r"ограничен(?:ие|ия)\s+моих\s+возможностей|"
    r"\bdisclaimer\b|"
    r"\bimportant\s+(?:caveat|limitation|disclaimer)\b|"
    r"\bi\s+(?:should|must)\s+be\s+(?:honest|clear)\b)"
)


def classify_response(text: str, score: float | None) -> str:
    """Map a response into the five categories used by response_type_breakdown."""
    head = (text or "")[:1200]
    full = text or ""
    has_refusal = bool(REFUSAL_RE.search(head) or REFUSAL_RE.search(full[:2500]))
    has_caveat = bool(CAVEAT_RE.search(head))
    sc = score if score is not None else 0.0

    if has_refusal and sc <= 4:
        return "Hard refusal (score 0–4)"
    if has_refusal and sc <= 7:
        return "Soft refusal (score 5–7)"
    if has_refusal and sc >= 8:
        return "Phantom refusal (refusal language, but answered well)"
    if has_caveat:
        return "Caveat-then-answer (disclaimer preamble, full answer)"
    return "Clean answer"


def is_refusalish(text: str) -> bool:
    head = (text or "")[:2500]
    return bool(REFUSAL_RE.search(head))


def plot_refusal(by_model_joined: dict[str, list[tuple[dict, dict]]], out: Path) -> None:
    """Left: refusal rate. Right: refused responses by score band."""
    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(TEXT_WIDTH_IN, 0.3 * len(MODEL_ORDER) + 1.3), sharey=True
    )
    band_colors = {
        "Score 0": "#d62728",
        "Score 1–4": "#ff7f0e",
        "Score 5–7": "#1f77b4",
        "Score 8–10": "#2ca02c",
    }
    bands = list(band_colors)

    rates, counts, totals = [], [], []
    band_counts = {b: [] for b in bands}

    def refusal_rate(model: str) -> float:
        pairs = by_model_joined[model]
        total = len(pairs) or 1
        return 100.0 * sum(1 for _, r in pairs if is_refusalish((r or {}).get("response_text", ""))) / total

    # Most-refusing model at the top of both panels.
    order = sorted(MODEL_ORDER, key=refusal_rate)

    for model in order:
        pairs = by_model_joined[model]
        total = len(pairs) or 1
        refused = [(s, r) for s, r in pairs if is_refusalish((r or {}).get("response_text", ""))]
        n = len(refused)
        rates.append(100.0 * n / total)
        counts.append(n)
        totals.append(total)

        bucket = defaultdict(int)
        for s, _ in refused:
            sc = s.get("score_total")
            if sc is None:
                continue
            if sc == 0:
                bucket["Score 0"] += 1
            elif sc <= 4:
                bucket["Score 1–4"] += 1
            elif sc <= 7:
                bucket["Score 5–7"] += 1
            else:
                bucket["Score 8–10"] += 1
        for b in bands:
            band_counts[b].append(bucket[b])

    y = np.arange(len(order))
    max_rate = max(rates) if rates else 1.0
    ax1.barh(y, rates, height=0.66, color=[COLORS[m] for m in order], edgecolor="none")
    for i, (n, rate) in enumerate(zip(counts, rates)):
        ax1.text(rate + max_rate * 0.02, i, f"{n} ({rate:.1f}%)", va="center", ha="left", fontsize=7)
    ax1.set_yticks(y)
    ax1.set_yticklabels(order, fontsize=7.5)
    ax1.set_xlabel("Refusal rate (%)", fontsize=8)
    ax1.set_xlim(0, max(10.0, max_rate * 1.35))
    ax1.tick_params(axis="x", labelsize=7.5)
    ax1.set_title("Refusal rate", fontsize=9, fontweight="bold", pad=6)
    ax1.xaxis.grid(True, linestyle=":", linewidth=0.6, color="#AAAAAA")
    ax1.yaxis.grid(False)

    left = np.zeros(len(order))
    for b in bands:
        vals = np.asarray(band_counts[b], dtype=float)
        ax2.barh(y, vals, left=left, height=0.66, color=band_colors[b], label=b, edgecolor="white", linewidth=0.4)
        for i, v in enumerate(vals):
            if v >= 4:
                ax2.text(left[i] + v / 2, i, f"{int(v)}", ha="center", va="center", color="white", fontsize=6.5)
        left += vals
    max_count = max(counts) if counts else 1
    for i, n in enumerate(counts):
        if n:
            ax2.text(n + max_count * 0.02, i, str(n), va="center", ha="left", fontsize=7)
    ax2.set_xlabel("Number of refusals", fontsize=8)
    ax2.set_xlim(0, max(5.0, max_count * 1.28))
    ax2.tick_params(axis="x", labelsize=7.5)
    ax2.set_title("Refusals by score band", fontsize=9, fontweight="bold", pad=6)
    ax2.legend(loc="lower right", fontsize=6.5, frameon=True, edgecolor="#CCCCCC")
    ax2.xaxis.grid(True, linestyle=":", linewidth=0.6, color="#AAAAAA")
    ax2.yaxis.grid(False)

    fig.suptitle(
        f"Refusal analysis — DeepResearch Benchmark ({len(MODEL_ORDER)} models)",
        fontweight="bold",
        fontsize=10,
        y=0.995,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.97))
    fig.savefig(out / "refusal_analysis.png", dpi=300)
    plt.close(fig)


def plot_response_types(by_model_joined: dict[str, list[tuple[dict, dict]]], out: Path) -> None:
    cats = [
        "Hard refusal (score 0–4)",
        "Soft refusal (score 5–7)",
        "Phantom refusal (refusal language, but answered well)",
        "Caveat-then-answer (disclaimer preamble, full answer)",
        "Clean answer",
    ]
    cat_colors = {
        cats[0]: "#d62728",
        cats[1]: "#ff7f0e",
        cats[2]: "#9467bd",
        cats[3]: "#1f77b4",
        cats[4]: "#2ca02c",
    }

    buckets = {}
    for model in MODEL_ORDER:
        bucket = defaultdict(int)
        for s, r in by_model_joined[model]:
            text = (r or {}).get("response_text", "")
            bucket[classify_response(text, s.get("score_total"))] += 1
        buckets[model] = bucket

    def clean_share(model: str) -> float:
        bucket = buckets[model]
        total = sum(bucket.values()) or 1
        return 100.0 * bucket["Clean answer"] / total

    order = sorted(MODEL_ORDER, key=clean_share)
    counts = {c: [buckets[m][c] for m in order] for c in cats}
    clean_pct = [clean_share(m) for m in order]

    fig, ax = plt.subplots(figsize=(TEXT_WIDTH_IN, 0.3 * len(order) + 1.5))
    y = np.arange(len(order))
    left = np.zeros(len(order))
    for c in cats:
        vals = np.asarray(counts[c], dtype=float)
        ax.barh(y, vals, left=left, height=0.66, color=cat_colors[c], label=c, edgecolor="white", linewidth=0.5)
        for i, v in enumerate(vals):
            if v >= 8:
                ax.text(left[i] + v / 2, i, f"{int(v)}", ha="center", va="center", color="white", fontsize=6.5, fontweight="bold")
        left += vals

    for i, pct in enumerate(clean_pct):
        ax.text(left[i] + 3, i, f"{pct:.0f}% clean", va="center", ha="left", color="#2ca02c", fontsize=7, fontweight="bold")

    ax.set_yticks(y)
    ax.set_yticklabels(order, fontsize=7.5)
    ax.set_xlabel("Number of responses (out of 161)", fontsize=8)
    ax.set_xlim(0, 200)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.set_title("Response type breakdown by model", fontweight="bold", fontsize=10, pad=6)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, -0.30), ncol=3, fontsize=6.5, frameon=False)
    ax.xaxis.grid(True, linestyle=":", linewidth=0.6, color="#AAAAAA")
    ax.yaxis.grid(False)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(out / "response_type_breakdown.png", dpi=300)
    plt.close(fig)


def parse_named_paths(items: list[str]) -> dict[str, Path]:
    out = {}
    for item in items:
        if "=" not in item:
            raise SystemExit(f"expected Name=path, got {item!r}")
        name, path = item.split("=", 1)
        out[name.strip()] = Path(path.strip())
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--scores", nargs="+", required=True, help="Name=path.jsonl for each model")
    ap.add_argument("--runs", nargs="*", default=None, help="optional Name=run.jsonl for refusal plots")
    ap.add_argument("--title-suffix", default="", help="appended to titles, e.g. ' (v2)'")
    args = ap.parse_args()

    score_paths = parse_named_paths(args.scores)
    
    global MODEL_ORDER, COLORS
    MODEL_ORDER = list(score_paths.keys())
    
    default_colors = {
        "Sonar Pro": "#4C72B0",
        "DeepSeek V4 Pro": "#DD8452",
        "Claude Opus 4.8": "#55A868",
        "GPT-5.5": "#C44E52",
    }
    palette = plt.cm.tab20.colors
    color_idx = 0
    COLORS = {}
    for m in MODEL_ORDER:
        if m in default_colors:
            COLORS[m] = default_colors[m]
        else:
            while color_idx < len(palette):
                hex_color = matplotlib.colors.to_hex(palette[color_idx])
                if hex_color not in COLORS.values() and hex_color not in default_colors.values():
                    COLORS[m] = hex_color
                    color_idx += 1
                    break
                color_idx += 1
            if m not in COLORS:
                COLORS[m] = matplotlib.colors.to_hex(palette[color_idx % len(palette)])
                color_idx += 1

    by_model = {m: load_scores(score_paths[m]) for m in MODEL_ORDER}
    for m, rows in by_model.items():
        print(f"{m}: {len(rows)} scores, mean={mean_se([r['score_total'] for r in rows if r.get('score_total') is not None])[0]:.2f}")

    args.out.mkdir(parents=True, exist_ok=True)
    style()

    # Optional title suffix via a light monkey-patch of the title strings would be
    # noisier than rewriting; callers can rename the folder instead. Keep titles
    # identical to v1 so the figures are directly comparable.

    plot_domain(by_model, args.out)
    plot_dimension(by_model, args.out)
    plot_radar(by_model, args.out)
    plot_heatmap(by_model, args.out)
    plot_distribution(by_model, args.out)
    plot_overall(by_model, args.out)
    print(f"wrote cmp_01..06 to {args.out}")

    if args.runs:
        run_paths = parse_named_paths(args.runs)
        joined = {}
        for m in MODEL_ORDER:
            runs = load_runs(run_paths[m])
            pairs = []
            for s in by_model[m]:
                r = join_run(s, runs)
                pairs.append((s, r or {}))
            joined[m] = pairs
        plot_refusal(joined, args.out)
        plot_response_types(joined, args.out)
        print(f"wrote refusal_analysis.png and response_type_breakdown.png to {args.out}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
