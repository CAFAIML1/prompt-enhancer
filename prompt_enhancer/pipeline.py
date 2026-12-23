"""Configurable Fast (1-stage) and Deep (multi-stage) prompt engineering pipeline."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .cancellation import CancellationToken
from .preserver import protect_technical_content, restore_technical_content, verify_fidelity
from .pricing import estimate_request_cost
from .profiles import ProfileStore, build_profile_system_prompt
from .prompts import strip_fences
from .providers import enhance_prompt_detailed

_ANALYSIS_SYSTEM_PROMPT = (
    "You are a requirements analyst. Analyze the user's Ukrainian or Russian task description "
    "and return ONLY a valid JSON object with these keys:\n"
    '- "objective": string (concise English statement of the core goal)\n'
    '- "mandatory_requirements": list of strings\n'
    '- "optional_requirements": list of strings\n'
    '- "constraints": list of strings\n'
    '- "prohibited_actions": list of strings\n'
    '- "ambiguities": list of strings (missing info or contradictions)\n'
    '- "assumptions": list of strings (safe explicit assumptions)\n'
    '- "complexity": "simple" | "medium" | "complex"\n\n'
    "Rules:\n"
    "- Preserve any placeholder token matching [[PE_KEEP_N]] verbatim.\n"
    "- Do NOT invent requirements the user did not state.\n"
    "- Output ONLY raw JSON (no prose or markdown)."
)


@dataclass(frozen=True)
class PipelineResult:
    """Output of the Fast or Deep prompt engineering pipeline."""

    text: str
    model: str
    provider: str
    profile_id: str
    pipeline_mode: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_calls: int = 1
    elapsed_sec: float = 0.0
    fallback_reason: str = ""
    ambiguities: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    fidelity_warnings: list[str] = field(default_factory=list)
    estimated_cost_usd: float | None = None


def _parse_analysis_json(raw: str) -> dict[str, Any] | None:
    cleaned = strip_fences(raw)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except ValueError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _str_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _combine_tokens(a: int | None, b: int | None) -> int | None:
    if a is None and b is None:
        return None
    return int(a or 0) + int(b or 0)


def run_pipeline(
    cfg: dict[str, Any],
    source: str,
    reply_language: str,
    *,
    profile_id: str | None = None,
    pipeline_mode: str | None = None,
    provider_override: str | None = None,
    profile_store: ProfileStore | None = None,
    on_status: Callable[[str], None] | None = None,
    cancel_token: CancellationToken | None = None,
) -> PipelineResult:
    """Run the prompt engineering pipeline (``fast`` = 1 call, ``deep`` = 2 calls + verify)."""
    started = time.monotonic()
    store = profile_store or ProfileStore()
    selected_id = profile_id or str(cfg.get("profile_id", "general"))
    profile = store.get_profile(selected_id)
    mode = (pipeline_mode or str(cfg.get("pipeline_mode", "fast"))).lower()
    if mode not in ("fast", "deep"):
        mode = "fast"

    # Deterministic protection before ANY LLM call
    bundle = protect_technical_content(source)
    has_tokens = bool(bundle.items)
    profile_sys = build_profile_system_prompt(
        profile,
        reply_language,
        has_preserved_tokens=has_tokens,
    )

    total_in: int | None = None
    total_out: int | None = None
    total_calls = 0
    ambiguities: list[str] = []
    assumptions: list[str] = []
    construct_input = bundle.masked_text

    if mode == "deep":
        if on_status:
            on_status("Stage 1/2: Analyzing intent & requirements...")
        analysis_res = enhance_prompt_detailed(
            cfg,
            bundle.masked_text,
            "none",
            on_status=on_status,
            provider_override=provider_override,
            cancel_token=cancel_token,
            system_prompt_override=_ANALYSIS_SYSTEM_PROMPT,
            raw_output=True,
        )
        total_calls += 1
        total_in = _combine_tokens(total_in, analysis_res.input_tokens)
        total_out = _combine_tokens(total_out, analysis_res.output_tokens)

        parsed = _parse_analysis_json(analysis_res.text)
        if parsed is not None:
            ambiguities = _str_list(parsed.get("ambiguities"))
            assumptions = _str_list(parsed.get("assumptions"))
            structured_json = json.dumps(parsed, indent=2, ensure_ascii=False)
            construct_input = (
                "Original draft:\n"
                f"{bundle.masked_text}\n\n"
                "Extracted requirements (JSON, do not invent anything beyond this):\n"
                f"{structured_json}"
            )
        if on_status:
            on_status("Stage 2/2: Constructing tailored prompt...")

    final_res = enhance_prompt_detailed(
        cfg,
        construct_input,
        reply_language,
        on_status=on_status,
        provider_override=provider_override,
        cancel_token=cancel_token,
        system_prompt_override=profile_sys,
    )
    total_calls += 1
    total_in = _combine_tokens(total_in, final_res.input_tokens)
    total_out = _combine_tokens(total_out, final_res.output_tokens)

    # Deterministic restoration & fidelity verification (0 extra API calls)
    restored_text, restore_warnings = restore_technical_content(final_res.text, bundle)
    fidelity_warnings = restore_warnings + verify_fidelity(source, restored_text, bundle)

    est_cost = None
    if total_in is not None and total_out is not None:
        est_cost = estimate_request_cost(
            final_res.model,
            total_in,
            total_out,
            custom_pricing=cfg.get("custom_pricing"),
        )

    return PipelineResult(
        text=restored_text,
        model=final_res.model,
        provider=final_res.provider,
        profile_id=profile.id,
        pipeline_mode=mode,
        input_tokens=total_in,
        output_tokens=total_out,
        total_calls=total_calls,
        elapsed_sec=time.monotonic() - started,
        fallback_reason=final_res.fallback_reason,
        ambiguities=ambiguities,
        assumptions=assumptions,
        fidelity_warnings=fidelity_warnings,
        estimated_cost_usd=est_cost,
    )
