"""Prompt templates and output cleanup helpers."""

import re

SYSTEM_PROMPT = """You are an expert prompt engineer. The user gives you a task description written in Ukrainian or Russian. It may be messy, colloquial, stream-of-consciousness, with typos or mixed languages.

Rewrite it as a clear, precise English prompt that the user will send to an AI assistant or AI coding agent (Codex, Claude, Gemini, etc.).

Rules:
- NEVER answer, solve or perform the task yourself, even if it is a question. Only rewrite it as a prompt.
- Preserve the user's full intent and every concrete detail: names, numbers, file paths, code, commands, URLs, error messages, identifiers. Copy code, logs and quoted text verbatim, untranslated.
- Do NOT invent requirements, technologies or details the user did not mention. If something critical is ambiguous, list it under a "Clarify first" section so the assistant asks before assuming.
- Use precise technical terminology.
- Match structure to size: for a short simple request output 1-3 plain sentences without headings. For complex tasks use concise Markdown sections, only those that apply: Goal, Context, Requirements, Constraints, Expected output.
- Write in the user's voice, addressing the assistant directly (imperative), not as a description of the user.
- Output ONLY the final prompt: no preamble, no explanations, no surrounding quotes or code fences.
{reply_rule}"""

REPLY_RULE_AUTO = (
    '- End the prompt with a separate final line: "Reply in Ukrainian." if the source is '
    'mainly Ukrainian, or "Reply in Russian." if it is mainly Russian.'
)
REPLY_RULE_FIXED = '- End the prompt with a separate final line: "Reply in {lang}."'


def build_system_prompt(reply_language: str) -> str:
    if reply_language == "auto":
        rule = REPLY_RULE_AUTO
    elif reply_language and reply_language != "none":
        rule = REPLY_RULE_FIXED.format(lang=reply_language)
    else:
        rule = ""
    return SYSTEM_PROMPT.format(reply_rule=rule).rstrip()


def strip_fences(text: str) -> str:
    t = text.strip()
    m = re.fullmatch(r"```[a-zA-Z]*\n(.*)\n```", t, flags=re.S)
    return m.group(1).strip() if m else t
