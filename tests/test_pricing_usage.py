"""Tests for token estimation, pricing, usage budgets, and fallback cost guard."""

from datetime import datetime
from pathlib import Path

from prompt_enhancer.config import default_config
from prompt_enhancer.pricing import (
    estimate_request_cost,
    estimate_tokens,
    format_cost_estimate,
    is_more_expensive,
)
from prompt_enhancer.usage_store import UsageStore


def test_estimate_tokens_cyrillic_costs_more_than_latin():
    latin = "Please refactor the HTTP client module."
    cyrillic = "Будь ласка, відрефактори модуль HTTP-клієнта."
    assert estimate_tokens(cyrillic) > estimate_tokens(latin)
    assert estimate_tokens("") == 0


def test_estimate_cost_and_expensive_fallback_check():
    cost = estimate_request_cost("gemini-flash-lite-latest", 1_000_000, 1_000_000)
    assert cost == 0.50
    assert estimate_request_cost("unknown-local-model", 100, 100) is None
    assert format_cost_estimate(None) == "cost N/A"
    assert format_cost_estimate(0.00001) == "~<$0.0001 est."

    assert is_more_expensive("gpt-4o", "gpt-4o-mini") is True
    assert is_more_expensive("gemini-flash-lite-latest", "gemini-flash-latest") is False


def test_usage_store_records_and_enforces_budgets(tmp_path: Path):
    store = UsageStore(path=tmp_path / "usage.json")
    now = datetime(2026, 12, 23, 21, 0, 0)
    store.record(1000, 500, 0.02, now=now)
    day_cost, month_cost = store.get_totals(now=now)
    assert day_cost == 0.02
    assert month_cost == 0.02

    cfg = default_config()
    cfg["max_cost_per_request_usd"] = 0.05
    cfg["daily_budget_usd"] = 0.03
    cfg["monthly_budget_usd"] = 0.10

    ok, msg = store.check_budget(cfg, 0.06, now=now)
    assert not ok and "per-request" in msg

    ok, msg = store.check_budget(cfg, 0.02, now=now)
    assert not ok and "Daily budget" in msg

    ok, _msg = store.check_budget(cfg, 0.005, now=now)
    assert ok
