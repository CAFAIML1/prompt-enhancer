"""Deterministic offline prompt quality evaluator for regression testing."""

from __future__ import annotations

from dataclasses import dataclass

from .preserver import protect_technical_content, verify_fidelity


@dataclass(frozen=True)
class EvaluationReport:
    """Quantitative quality scores (0.0 to 1.0) without relying on an LLM judge."""

    preservation_score: float
    identifier_score: float
    constraint_score: float
    reply_language_score: float
    conciseness_score: float
    overall_score: float
    warnings: list[str]


def evaluate_prompt_pair(
    original: str,
    generated: str,
    *,
    expected_reply_language: str = "Ukrainian",
    expected_terms: list[str] | None = None,
) -> EvaluationReport:
    """Score a generated English prompt against ``original`` deterministically."""
    bundle = protect_technical_content(original)
    warnings = verify_fidelity(original, generated, bundle)

    # Preservation score for fenced code, stack traces, URLs, and paths
    if bundle.items:
        kept = sum(1 for item in bundle.items if item.original in generated)
        preservation_score = kept / len(bundle.items)
    else:
        preservation_score = 1.0

    # Expected identifiers / terms
    terms = expected_terms or []
    if terms:
        hits = sum(1 for term in terms if term in generated)
        identifier_score = hits / len(terms)
    else:
        missing_id_warn = any("Identifier(s) missing" in w for w in warnings)
        identifier_score = 0.5 if missing_id_warn else 1.0

    # Negative constraints
    neg_warn = any("negative restriction" in w for w in warnings)
    constraint_score = 0.0 if neg_warn else 1.0

    # Reply language line compliance
    if expected_reply_language and expected_reply_language != "none":
        reply_ok = f"Reply in {expected_reply_language}." in generated
        reply_language_score = 1.0 if reply_ok else 0.0
    else:
        reply_language_score = 1.0

    # Conciseness sanity (avoid extreme blowup for short inputs)
    ratio = len(generated) / max(len(original), 1)
    conciseness_score = 1.0 if ratio <= 6.0 else max(0.2, 6.0 / ratio)

    overall = (
        0.30 * preservation_score
        + 0.25 * identifier_score
        + 0.20 * constraint_score
        + 0.15 * reply_language_score
        + 0.10 * conciseness_score
    )
    return EvaluationReport(
        preservation_score=round(preservation_score, 3),
        identifier_score=round(identifier_score, 3),
        constraint_score=round(constraint_score, 3),
        reply_language_score=round(reply_language_score, 3),
        conciseness_score=round(conciseness_score, 3),
        overall_score=round(overall, 3),
        warnings=warnings,
    )
