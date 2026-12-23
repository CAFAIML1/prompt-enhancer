"""Offline token estimation, indicative pricing table, and fallback cost guard."""

from __future__ import annotations

import math
from typing import Any

# Indicative USD per 1M tokens (estimates only; users can override via custom_pricing).
DEFAULT_PRICING: dict[str, dict[str, float]] = {
    "gemini-flash-lite-latest": {"input_per_1m": 0.10, "output_per_1m": 0.40},
    "gemini-3.5-flash-lite": {"input_per_1m": 0.10, "output_per_1m": 0.40},
    "gemini-3.1-flash-lite": {"input_per_1m": 0.10, "output_per_1m": 0.40},
    "gemini-flash-latest": {"input_per_1m": 0.30, "output_per_1m": 2.50},
    "gemini-3.5-flash": {"input_per_1m": 0.30, "output_per_1m": 2.50},
    "gpt-4.1-nano": {"input_per_1m": 0.10, "output_per_1m": 0.40},
    "gpt-4o-mini": {"input_per_1m": 0.15, "output_per_1m": 0.60},
    "gpt-4.1-mini": {"input_per_1m": 0.40, "output_per_1m": 1.60},
    "gpt-4o": {"input_per_1m": 2.50, "output_per_1m": 10.00},
    "claude-haiku-4-5": {"input_per_1m": 1.00, "output_per_1m": 5.00},
    "claude-sonnet-4-5": {"input_per_1m": 3.00, "output_per_1m": 15.00},
}


def estimate_tokens(text: str) -> int:
    """Estimate token count using a lightweight script-aware heuristic (no heavy deps)."""
    if not text:
        return 0
    cyrillic = sum(1 for ch in text if "\u0400" <= ch <= "\u04ff")
    other = len(text) - cyrillic
    # Cyrillic typically costs ~1.3-2x more tokens than English across modern tokenizers.
    estimated = (cyrillic / 2.1) + (other / 4.0)
    return max(1, math.ceil(estimated))


def get_model_pricing(
    model: str,
    custom_pricing: dict[str, Any] | None = None,
) -> tuple[float, float] | None:
    """Return ``(input_per_1m, output_per_1m)`` USD estimate, or ``None`` if unknown."""
    if custom_pricing and isinstance(custom_pricing.get(model), dict):
        entry = custom_pricing[model]
        try:
            return float(entry["input_per_1m"]), float(entry["output_per_1m"])
        except (KeyError, TypeError, ValueError):
            pass
    default_entry = DEFAULT_PRICING.get(model)
    if default_entry is not None:
        return default_entry["input_per_1m"], default_entry["output_per_1m"]
    return None


def estimate_request_cost(
    model: str,
    input_tokens: int,
    output_tokens: int,
    custom_pricing: dict[str, Any] | None = None,
) -> float | None:
    """Return estimated USD cost (marked as estimate), or ``None`` when pricing is unknown."""
    pricing = get_model_pricing(model, custom_pricing)
    if pricing is None:
        return None
    in_rate, out_rate = pricing
    return (max(0, input_tokens) * in_rate + max(0, output_tokens) * out_rate) / 1_000_000.0


def is_more_expensive(
    candidate_model: str,
    primary_model: str,
    custom_pricing: dict[str, Any] | None = None,
) -> bool:
    """Return True if ``candidate_model`` has strictly higher known output rate than primary."""
    primary_p = get_model_pricing(primary_model, custom_pricing)
    cand_p = get_model_pricing(candidate_model, custom_pricing)
    if primary_p is None or cand_p is None:
        return False
    return cand_p[1] > primary_p[1] or cand_p[0] > primary_p[0]


def format_cost_estimate(cost_usd: float | None) -> str:
    """Format an estimated USD cost for compact UI display."""
    if cost_usd is None:
        return "cost N/A"
    if cost_usd < 0.0001:
        return "~<$0.0001 est."
    return f"~${cost_usd:.4f} est."
