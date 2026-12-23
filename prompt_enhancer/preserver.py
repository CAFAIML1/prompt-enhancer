"""Deterministic preservation of technical content and fidelity verification."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_FENCE_RE = re.compile(r"```[^\n]*\n[\s\S]*?```")
_TRACEBACK_RE = re.compile(
    r"Traceback \(most recent call last\):[\s\S]*?"
    r"(?:\n[A-Za-z_][A-Za-z0-9_.]*(?:Error|Exception|Interrupt|Exit):[^\n]*)"
)
_URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+?(?=[.,:;!?]*(?:\s|$))")
_WIN_PATH_RE = re.compile(
    r"[A-Za-z]:\\(?:[^\s\\/:*?\"<>|\r\n]+\\)*[^\s\\/:*?\"<>|\r\n]+?(?=[.,:;!?]*(?:\s|$))"
)
_UNIX_PATH_RE = re.compile(
    r"(?<![A-Za-z0-9_])/(?:[A-Za-z0-9_.\-]+/)+[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)*"
)
_INLINE_CODE_RE = re.compile(r"`([^`\n]{2,80})`")
_QUOTED_RE = re.compile(r'["“]([^"”\n]{3,80})["”]')

_NEGATIVE_MARKERS = (
    "не змінюй",
    "не чіпай",
    "не додавай",
    "не видаляй",
    "не використовуй",
    "не меняй",
    "не трогай",
    "не добавляй",
    "не удаляй",
    "не используй",
    "do not ",
    "don't ",
    "never ",
    "without ",
    "must not ",
)

_PLACEHOLDER_FMT = "[[PE_KEEP_{index}]]"


@dataclass(frozen=True)
class PreservedItem:
    """A single technically significant fragment masked before LLM rewriting."""

    token: str
    kind: str
    original: str


@dataclass
class PreservationBundle:
    """Masked text paired with ordered preserved fragments."""

    masked_text: str
    items: list[PreservedItem] = field(default_factory=list)


def _mask_pattern(
    text: str,
    pattern: re.Pattern[str],
    kind: str,
    items: list[PreservedItem],
    *,
    min_len: int = 1,
) -> str:
    def _replace(match: re.Match[str]) -> str:
        raw = match.group(0)
        if len(raw) < min_len or "[[PE_KEEP_" in raw:
            return raw
        token = _PLACEHOLDER_FMT.format(index=len(items))
        items.append(PreservedItem(token=token, kind=kind, original=raw))
        return token

    return pattern.sub(_replace, text)


def protect_technical_content(text: str) -> PreservationBundle:
    """Replace code blocks, tracebacks, URLs, and file paths with stable placeholders."""
    if not text:
        return PreservationBundle(masked_text=text)
    items: list[PreservedItem] = []
    masked = text
    masked = _mask_pattern(masked, _FENCE_RE, "code_block", items)
    masked = _mask_pattern(masked, _TRACEBACK_RE, "stack_trace", items)
    masked = _mask_pattern(masked, _URL_RE, "url", items)
    masked = _mask_pattern(masked, _WIN_PATH_RE, "path", items, min_len=4)
    masked = _mask_pattern(masked, _UNIX_PATH_RE, "path", items, min_len=5)
    return PreservationBundle(masked_text=masked, items=items)


def restore_technical_content(
    generated: str,
    bundle: PreservationBundle,
) -> tuple[str, list[str]]:
    """Restore preserved placeholders verbatim.

    Returns ``(restored_text, warnings)``. If the LLM dropped a preserved item,
    it is appended in a dedicated ``### Preserved Technical Details`` section so
    technically significant content is never silently lost.
    """
    if not bundle.items:
        return generated, []

    restored = generated
    dropped: list[PreservedItem] = []
    for item in bundle.items:
        if item.token in restored:
            restored = restored.replace(item.token, item.original)
        elif item.original in restored:
            # Model echoed the original content verbatim without keeping the token.
            continue
        else:
            dropped.append(item)

    warnings: list[str] = []
    if dropped:
        warnings.append(
            f"Restored {len(dropped)} preserved item(s) that the model omitted: "
            + ", ".join(sorted({d.kind for d in dropped}))
            + "."
        )
        appendix_lines = ["", "### Preserved Technical Details"]
        for item in dropped:
            appendix_lines.append(item.original)
        restored = restored.rstrip() + "\n" + "\n\n".join(appendix_lines).strip()
        restored = restored.replace("\n### Preserved", "\n\n### Preserved")
        # Keep formatting clean
        restored = re.sub(r"\n{3,}", "\n\n", restored)

    return restored, warnings


def verify_fidelity(
    original: str,
    generated: str,
    bundle: PreservationBundle | None = None,
) -> list[str]:
    """Run deterministic checks comparing ``original`` against ``generated``."""
    warnings: list[str] = []
    gen_lower = generated.lower()
    orig_lower = original.lower()

    if bundle is not None:
        for item in bundle.items:
            if item.original not in generated:
                warnings.append(f"Preserved {item.kind} may have been altered.")

    # Inline backticked identifiers (skip obvious Ukrainian/Russian prose inside backticks)
    missing_ids: list[str] = []
    for match in _INLINE_CODE_RE.finditer(original):
        ident = match.group(1).strip()
        if ident and ident.isascii() and ident not in generated and ident not in missing_ids:
            missing_ids.append(ident)
    if missing_ids:
        sample = ", ".join(f"`{i}`" for i in missing_ids[:5])
        warnings.append(f"Identifier(s) missing from generated prompt: {sample}.")

    # Quoted ASCII literals
    missing_quotes: list[str] = []
    for match in _QUOTED_RE.finditer(original):
        literal = match.group(1).strip()
        if (
            literal
            and literal.isascii()
            and literal not in generated
            and literal not in missing_quotes
        ):
            missing_quotes.append(literal)
    if missing_quotes:
        sample = ", ".join(f'"{q}"' for q in missing_quotes[:3])
        warnings.append(f"Quoted literal(s) may be missing: {sample}.")

    # Negative constraints check
    has_orig_negative = any(marker in orig_lower for marker in _NEGATIVE_MARKERS)
    has_gen_negative = any(
        marker in gen_lower
        for marker in ("do not", "don't", "never", "without", "must not", "avoid", "no ")
    )
    if has_orig_negative and not has_gen_negative:
        warnings.append("Source contains negative restriction(s) that may have been weakened.")

    return warnings
