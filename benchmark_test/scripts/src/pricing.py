from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TokenPricing:
    input_per_million: float | None
    output_per_million: float | None


# Prices are intentionally explicit and model-specific.
# Update these values if your billing terms change.
MODEL_PRICING: dict[str, TokenPricing] = {
    "alibaba/tongyi-deepresearch-30b-a3b": TokenPricing(None, None),
    "perplexity/sonar-deep-research": TokenPricing(None, None),
    "openai/gpt-5.5": TokenPricing(None, None),
    "anthropic/claude-opus-4.8-fast": TokenPricing(None, None),
    "deepseek/deepseek-v4-pro": TokenPricing(None, None),
    "z-ai/glm-5.2": TokenPricing(0.49, 1.54),
    "moonshotai/kimi-k2.6": TokenPricing(0.5795, 2.44),
    "deepseek/deepseek-v4-pro-0813": TokenPricing(0.435, 0.87),
    "deepseek/deepseek-v4-flash-0731": TokenPricing(0.08, 0.18),
    "minimax/minimax-m3": TokenPricing(0.30, 1.20),
    "qwen/qwen3.7-max": TokenPricing(1.475, 4.425),
    "thinkingmachines/inkling": TokenPricing(0.95, 4.05),
    "meituan/longcat-2.0": TokenPricing(0.30, 1.20),
    "google/gemini-3.1-pro-preview": TokenPricing(2.00, 12.00),
}


def estimate_cost(
    model_slug: str,
    token_usage: dict[str, Any] | None,
) -> tuple[float | None, str]:
    pricing = MODEL_PRICING.get(model_slug)
    if pricing is None:
        return None, "unknown_model"

    if token_usage is None:
        return None, "unknown_no_usage"

    prompt_tokens = _extract_int(token_usage, "prompt_tokens")
    completion_tokens = _extract_int(token_usage, "completion_tokens")
    if prompt_tokens is None or completion_tokens is None:
        return None, "unknown_missing_token_fields"

    if pricing.input_per_million is None or pricing.output_per_million is None:
        return None, "estimated_missing_price_table"

    input_cost = (prompt_tokens / 1_000_000) * pricing.input_per_million
    output_cost = (completion_tokens / 1_000_000) * pricing.output_per_million
    return input_cost + output_cost, "estimated_from_usage"


def _extract_int(payload: dict[str, Any], key: str) -> int | None:
    value = payload.get(key)
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None

